"""Carry out planned faults around the real request handler."""

from collections.abc import Sequence
from dataclasses import replace

from trafficlab.engine.clock import Clock
from trafficlab.engine.handler import Handler
from trafficlab.models import FaultKind, Job, Origin, Outcome


def injecting_handler(send: Handler, timeouts_s: Sequence[float], clock: Clock) -> Handler:
    async def handle(job: Job) -> Outcome:
        fault = job.fault
        if fault is None:
            return await send(job)
        started = clock.now()
        if fault.kind is FaultKind.LATENCY:
            await clock.sleep_until(started + fault.delay_s)
            # The time actually spent, so that a late timer is not blamed on the backend.
            delay_s = clock.now() - started
            return replace(await send(job), started=started, injected_delay_s=delay_s)
        if fault.kind is FaultKind.TIMEOUT:  # occupies the worker, as a real one would
            await clock.sleep_until(started + timeouts_s[job.endpoint])
        label = f"http_{fault.status}" if fault.status else fault.kind.value
        return Outcome(job, Origin.INJECTED, started, clock.now(), error_kind=label)

    return handle
