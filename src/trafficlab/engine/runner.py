"""Wire scheduler, executor, transport and recorder together for one test run."""

import asyncio
import logging
import random
import secrets
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime

from trafficlab.config.models import Config
from trafficlab.engine.clock import Clock, MonotonicClock, fine_timers
from trafficlab.engine.executor import Executor
from trafficlab.engine.handler import transport_handler
from trafficlab.engine.safety import build_limiter
from trafficlab.engine.scheduler import arrival_offsets, pace
from trafficlab.engine.source import JobSource
from trafficlab.engine.users import VirtualUsers
from trafficlab.failures import FaultPlanner, injecting_handler
from trafficlab.limits import RateGate
from trafficlab.metrics import Counts, LoadGauge, Recorder, TimelineRow
from trafficlab.models import Outcome
from trafficlab.transport.aiohttp_transport import AiohttpTransport
from trafficlab.transport.base import Request, Transport
from trafficlab.workloads.selector import WeightedSelector

_TICK_S = 1.0
_log = logging.getLogger(__name__)

OnTick = Callable[[TimelineRow, Counts], None]
TransportFactory = Callable[[int], AbstractAsyncContextManager[Transport]]


@dataclass(frozen=True, slots=True)
class RunResult:
    recorder: Recorder
    load: LoadGauge
    seed: int
    started_at: datetime
    window_s: float  # measured scheduling window, shorter than configured if interrupted
    interrupted: bool
    unreleased: int  # due within the window, but scheduling was too far behind to send them


async def run_test(
    config: Config,
    requests: Sequence[Request],
    *,
    stop: asyncio.Event,
    force: asyncio.Event,
    transport_factory: TransportFactory = AiohttpTransport,
    on_tick: OnTick | None = None,
) -> RunResult:
    with fine_timers() as slack_s:
        return await _run(
            config, requests, stop, force, MonotonicClock(slack_s), transport_factory, on_tick
        )


async def _run(
    config: Config,
    requests: Sequence[Request],
    stop: asyncio.Event,
    force: asyncio.Event,
    clock: Clock,
    transport_factory: TransportFactory,
    on_tick: OnTick | None,
) -> RunResult:
    seed = config.workload.seed
    if seed is None:
        seed = secrets.randbits(32)
    endpoints = config.workload.endpoints
    selector = WeightedSelector([e.weight for e in endpoints], random.Random(f"{seed}:endpoints"))
    offsets = arrival_offsets(
        config.segments(), config.workload.arrivals, random.Random(f"{seed}:arrivals")
    )
    limiter = build_limiter(config)
    injection = config.failure_injection
    if injection is not None and not injection.enabled:
        injection = None
    planner = FaultPlanner(injection, random.Random(f"{seed}:faults")) if injection else None
    timeouts_s = [request.timeout_s for request in requests]
    drain_timeout_s = max(timeouts_s) + (injection.max_delay_s if injection else 0) + 1
    started_at = datetime.now(UTC)
    start = clock.now()
    measure_from = start + config.test.warmup_s
    recorder = Recorder(len(endpoints), measure_from)
    max_in_flight = config.test.effective_max_in_flight
    load = LoadGauge(max_in_flight, measure_from)
    measure_until = measure_from + config.test.duration_s
    stopped_at: float | None = None
    users = None
    if config.workload.virtual_users is not None:
        users = VirtualUsers(
            config.workload.virtual_users,
            random.Random(f"{seed}:users"),
            clock,
            start=start,
            until=measure_until,
        )

    source = JobSource(
        users.arrivals() if users else pace(offsets, clock, start),
        selector,
        planner,
        load,
        clock,
        measure_from=measure_from,
        measure_until=measure_until,
        count_remaining=lambda: 0 if users else sum(1 for _ in offsets),
    )

    def record(outcome: Outcome) -> None:
        recorder.record(outcome)
        if users:
            users.completed()

    async def note_stop() -> None:
        nonlocal stopped_at
        await stop.wait()
        stopped_at = clock.now()
        load.close(stopped_at)

    _log.info("run_started seed=%d endpoints=%d", seed, len(endpoints))
    async with transport_factory(config.test.concurrency) as transport:
        expected = [endpoint.expected_status for endpoint in endpoints]
        handler = transport_handler(transport, requests, expected, clock)
        if planner:
            handler = injecting_handler(handler, timeouts_s, clock)
        executor = Executor(
            handler,
            record,
            concurrency=config.test.concurrency,
            max_in_flight=max_in_flight,
            policy=config.queue.overload,
            gate=RateGate(limiter, clock) if limiter else None,
            on_load_change=lambda in_flight, queued: load.update(clock.now(), in_flight, queued),
        )

        async def tick() -> None:
            deadline = measure_from
            while True:
                deadline += _TICK_S
                await clock.sleep_until(deadline)
                row = recorder.tick(clock.now(), executor.busy, executor.queued)
                if on_tick and row:
                    on_tick(row, recorder.totals)

        async with asyncio.TaskGroup() as group:
            ticker = group.create_task(tick())
            stop_watcher = group.create_task(note_stop())
            await executor.run(
                source.jobs(),
                stop=stop,
                force=force,
                drain_timeout_s=drain_timeout_s,
            )
            ticker.cancel()
            stop_watcher.cancel()

    recorder.tick(clock.now(), 0, 0)
    window = config.test.duration_s
    if stopped_at is not None:
        window = min(window, max(0.0, stopped_at - measure_from))
    _log.info("run_finished offered=%d interrupted=%s", recorder.totals.offered, stop.is_set())
    return RunResult(recorder, load, seed, started_at, window, stop.is_set(), source.unreleased)
