import asyncio
import math
import random
from itertools import pairwise

from hypothesis import given
from hypothesis import strategies as st

from tests.conftest import VirtualClock
from trafficlab.config import parse_config
from trafficlab.config.models import ArrivalProcess
from trafficlab.engine.scheduler import arrival_offsets, pace
from trafficlab.workloads import Segment, build_segments

UNIFORM, POISSON = ArrivalProcess.UNIFORM, ArrivalProcess.POISSON


def offsets(
    segments: list[Segment], process: ArrivalProcess = UNIFORM, seed: int = 1
) -> list[float]:
    return list(arrival_offsets(segments, process, random.Random(seed)))


def test_constant_rate_has_exact_count_and_spacing() -> None:
    times = offsets([Segment(30, 100, 100)])

    assert len(times) == 3000
    assert all(math.isclose(b - a, 0.01, abs_tol=1e-9) for a, b in pairwise(times))


def test_no_drift_over_a_simulated_hour() -> None:
    times = offsets([Segment(3600, 7, 7)])

    assert len(times) == 7 * 3600
    assert math.isclose(times[-1], (len(times) - 1) / 7, abs_tol=1e-6)


def test_linear_segment_follows_the_integral_of_the_rate() -> None:
    times = offsets([Segment(10, 0, 100)])

    assert len(times) == 500
    assert abs(sum(t < 5 for t in times) - 125) <= 1


def test_poisson_mean_and_variance_match_the_rate() -> None:
    times = offsets([Segment(1000, 100, 100)], POISSON)
    gaps = [b - a for a, b in pairwise(times)]
    mean = sum(gaps) / len(gaps)
    variance = sum((g - mean) ** 2 for g in gaps) / len(gaps)

    assert abs(len(times) - 100_000) < 3 * math.sqrt(100_000)
    assert math.isclose(mean, 0.01, rel_tol=0.01)
    assert math.isclose(variance, 0.0001, rel_tol=0.05)


def test_same_seed_gives_same_schedule() -> None:
    segments = [Segment(5, 50, 50)]

    assert offsets(segments, POISSON, 7) == offsets(segments, POISSON, 7)
    assert offsets(segments, POISSON, 7) != offsets(segments, POISSON, 8)


rates = st.floats(min_value=0, max_value=500)
segment_lists = st.lists(
    st.builds(Segment, st.floats(min_value=0.01, max_value=5), rates, rates), min_size=1, max_size=5
)


@given(segment_lists, st.sampled_from([UNIFORM, POISSON]))
def test_times_are_ordered_and_within_the_profile(
    segments: list[Segment], process: ArrivalProcess
) -> None:
    times = offsets(segments, process)
    total = sum(s.duration_s for s in segments)

    assert all(0 <= t <= total + 1e-6 for t in times)
    assert all(b >= a - 1e-9 for a, b in pairwise(times))
    if process is UNIFORM:
        assert abs(len(times) - sum(s.area for s in segments)) <= 1


def test_warmup_is_prepended() -> None:
    config = parse_config(
        "target: {base_url: 'http://localhost'}\n"
        "workload: {endpoints: [{path: /}]}\n"
        "test: {duration_s: 10, warmup_s: 2, rate_rps: 5}"
    )

    assert build_segments(config) == [Segment(2, 5, 5), Segment(10, 5, 5)]


async def test_pace_releases_every_arrival_even_when_late() -> None:
    clock = VirtualClock()
    clock.time = 10.0

    released = [t async for t in pace([0.0, 0.5, 20.0], clock, start=0.0)]

    assert released == [0.0, 0.5, 20.0]
    assert clock.time == 20.0


async def test_overdue_arrivals_are_released_in_large_batches() -> None:
    """Regression: 100 releases per loop turn let lag grow without bound under overload."""
    turns = 0

    async def count_turns() -> None:
        nonlocal turns
        while True:
            turns += 1
            await asyncio.sleep(0)

    clock = VirtualClock()
    clock.time = 100.0
    counter = asyncio.create_task(count_turns())
    released = [t async for t in pace([0.0] * 5000, clock, start=0.0)]
    counter.cancel()

    assert len(released) == 5000
    assert 2 <= turns <= 10  # yields to workers, but not once per 100 arrivals
