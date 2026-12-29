"""A fixed worker pool fed by a bounded queue. Task count never depends on load."""

import asyncio
from collections.abc import AsyncIterable, Callable

from trafficlab.config.models import OverloadPolicy
from trafficlab.engine.handler import Handler
from trafficlab.limits.gate import RateGate
from trafficlab.models import Job, Origin, Outcome


class Executor:
    """Single use. Every job taken from the source produces exactly one recorded outcome."""

    def __init__(
        self,
        handler: Handler,
        record: Callable[[Outcome], None],
        *,
        concurrency: int,
        max_in_flight: int,
        policy: OverloadPolicy,
        gate: RateGate | None = None,
        on_load_change: Callable[[int, int], None] = lambda in_flight, queued: None,
    ) -> None:
        if not 1 <= concurrency <= max_in_flight:
            raise ValueError("require 1 <= concurrency <= max_in_flight")
        self._handler = handler
        self._record = record
        self._concurrency = concurrency
        self._max_in_flight = max_in_flight
        self._policy = policy
        self._gate = gate
        self._on_load_change = on_load_change
        self._gate_turn = asyncio.Lock()
        # Bounded by the admission check below; None tells a worker to exit.
        self._queue: asyncio.Queue[Job | None] = asyncio.Queue()
        self._busy = 0
        self._waiting = 0  # not qsize(), which also counts shutdown markers
        self._has_space = asyncio.Event()

    @property
    def busy(self) -> int:
        """Requests currently on the wire."""
        return self._busy

    @property
    def queued(self) -> int:
        return self._waiting

    async def run(
        self,
        jobs: AsyncIterable[Job],
        *,
        stop: asyncio.Event,
        force: asyncio.Event,
        drain_timeout_s: float,
    ) -> None:
        """Run until the source ends or ``stop`` is set, then drain.

        Draining ends after ``drain_timeout_s`` or when ``force`` is set; whatever is
        unfinished then is recorded as cancelled.
        """
        try:
            async with asyncio.TaskGroup() as group:
                workers = [group.create_task(self._work()) for _ in range(self._concurrency)]
                producer = group.create_task(self._produce(jobs))
                stopper = group.create_task(stop.wait())
                await asyncio.wait({producer, stopper}, return_when=asyncio.FIRST_COMPLETED)
                producer.cancel()
                stopper.cancel()

                for _ in workers:
                    self._queue.put_nowait(None)
                drained = group.create_task(_finish(workers))
                forced = group.create_task(force.wait())
                await asyncio.wait(
                    {drained, forced},
                    timeout=drain_timeout_s,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                forced.cancel()
                for worker in workers:
                    worker.cancel()
        finally:
            while not self._queue.empty():
                if (job := self._queue.get_nowait()) is not None:
                    self._change_load(waiting=-1)
                    self._record(Outcome(job, Origin.CANCELLED))

    async def _produce(self, jobs: AsyncIterable[Job]) -> None:
        async for job in jobs:
            await self._admit(job)

    async def _admit(self, job: Job) -> None:
        while self._busy + self._waiting >= self._max_in_flight:
            if self._policy is OverloadPolicy.BLOCK:
                self._has_space.clear()
                try:
                    await self._has_space.wait()
                except asyncio.CancelledError:
                    self._record(Outcome(job, Origin.CANCELLED))
                    raise
                continue
            oldest = None
            if self._policy is OverloadPolicy.DROP_OLDEST and self._waiting:
                oldest = self._queue.get_nowait()
                self._change_load(waiting=-1)
            if oldest is None:  # drop_new, or nothing is waiting that could make room
                self._record(Outcome(job, Origin.DROPPED))
                return
            self._record(Outcome(oldest, Origin.DROPPED))
        self._queue.put_nowait(job)
        self._change_load(waiting=1)

    def _change_load(self, *, busy: int = 0, waiting: int = 0) -> None:
        self._busy += busy
        self._waiting += waiting
        self._on_load_change(self._busy, self._waiting)

    async def _next(self) -> Job | None:
        if self._gate is None:
            return await self._queue.get()
        # One worker at a time waits for the limiter. The job stays in the queue meanwhile,
        # so it still counts as queued and drop_oldest can still discard it.
        async with self._gate_turn:
            await self._gate.ready()
            job = await self._queue.get()
            if job is not None:
                self._gate.consume()
            return job

    async def _work(self) -> None:
        while (job := await self._next()) is not None:
            self._change_load(busy=1, waiting=-1)
            try:
                self._record(await self._handler(job))
            except asyncio.CancelledError:
                self._record(Outcome(job, Origin.CANCELLED))
                raise
            finally:
                self._change_load(busy=-1)
                self._has_space.set()


async def _finish(workers: list[asyncio.Task[None]]) -> None:
    await asyncio.wait(workers)
