"""Turn arrival times into jobs until the test window ends."""

from collections.abc import AsyncGenerator, AsyncIterator, Callable
from contextlib import aclosing

from trafficlab.engine.clock import Clock
from trafficlab.failures import FaultPlanner
from trafficlab.metrics import LoadGauge
from trafficlab.models import Job
from trafficlab.workloads.selector import WeightedSelector

# Arrivals due just before the end may be released slightly after it, but not later than this.
_RELEASE_GRACE_S = 0.5


class JobSource:
    def __init__(
        self,
        arrivals: AsyncGenerator[float, None],
        selector: WeightedSelector,
        planner: FaultPlanner | None,
        load: LoadGauge,
        clock: Clock,
        *,
        measure_from: float,
        measure_until: float,
        count_remaining: Callable[[], int],
    ) -> None:
        self._arrivals = arrivals
        self._selector = selector
        self._planner = planner
        self._load = load
        self._clock = clock
        self._measure_from = measure_from
        self._measure_until = measure_until
        self._count_remaining = count_remaining
        self.unreleased = 0

    async def jobs(self) -> AsyncIterator[Job]:
        async with aclosing(self._arrivals) as arrivals:
            async for intended in arrivals:
                released = self._clock.now()
                if released > self._measure_until + _RELEASE_GRACE_S:
                    self.unreleased = 1 + self._count_remaining()
                    break
                offset = intended - self._measure_from
                fault = self._planner.plan(offset) if self._planner else None
                yield Job(self._selector.pick(), intended, released, fault)
        # The last arrival precedes the end of the window; finish the window.
        await self._clock.sleep_until(self._measure_until)
        self._load.close(self._clock.now())
