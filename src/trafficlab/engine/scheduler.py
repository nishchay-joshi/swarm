"""Open-loop arrival scheduling: arrival times never depend on how fast responses return."""

import asyncio
import random
from collections.abc import AsyncIterator, Iterable, Iterator

from trafficlab.config.models import ArrivalProcess
from trafficlab.engine.clock import Clock
from trafficlab.workloads.profiles import Segment

_EPSILON = 1e-9
# A loop turn takes milliseconds under load, so a small cap limits the release rate itself
# (measured: 100 gave 2.8 s of lag under overload, 1000 gave 9 ms at concurrency 100).
_MAX_DISPATCHES_WITHOUT_YIELD = 1_000


def arrival_offsets(
    segments: Iterable[Segment], process: ArrivalProcess, rng: random.Random
) -> Iterator[float]:
    """Yield arrival times in seconds from the start, in non-decreasing order.

    Arrivals are placed where the integral of the rate reaches successive targets:
    1 apart for uniform arrivals, Exp(1) apart for a (non-homogeneous) Poisson process.
    """

    def step() -> float:
        return 1.0 if process is ArrivalProcess.UNIFORM else rng.expovariate(1.0)

    segment_start = 0.0
    area_before = 0.0
    target = 0.0 if process is ArrivalProcess.UNIFORM else step()
    for segment in segments:
        area_after = area_before + segment.area
        while target < area_after - _EPSILON:
            yield segment_start + segment.time_at(target - area_before)
            target += step()
        area_before = area_after
        segment_start += segment.duration_s


async def pace(offsets: Iterable[float], clock: Clock, start: float) -> AsyncIterator[float]:
    """Yield each intended absolute send time once it is due.

    When behind schedule, due arrivals are released back to back (never skipped), with
    a periodic yield so that workers can still run.
    """
    released = 0
    for offset in offsets:
        intended = start + offset
        if intended > clock.now():
            await clock.sleep_until(intended)
            released = 0
        elif released >= _MAX_DISPATCHES_WITHOUT_YIELD:
            await asyncio.sleep(0)
            released = 0
        released += 1
        yield intended
