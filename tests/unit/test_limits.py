import asyncio
from collections.abc import AsyncIterator
from itertools import pairwise

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tests.conftest import VirtualClock
from trafficlab.config.models import OverloadPolicy
from trafficlab.engine.clock import MonotonicClock
from trafficlab.engine.executor import Executor
from trafficlab.limits import Gcra, LeakyBucketConfig, RateGate
from trafficlab.models import Job, Origin, Outcome


def admit(limiter: Gcra, gaps: list[float]) -> list[float]:
    """Requests arrive after the given gaps; return when each one gets through."""
    now, admitted = 0.0, []
    for gap in gaps:
        now = max(now + gap, limiter.ready_at())
        limiter.consume(now)
        admitted.append(now)
    return admitted


@given(
    rate=st.floats(0.5, 1000),
    burst=st.integers(1, 50),
    gaps=st.lists(st.sampled_from([0.0, 0.001, 0.05, 1.0, 10.0]), min_size=1, max_size=150),
)
def test_no_window_ever_exceeds_the_allowance(rate: float, burst: int, gaps: list[float]) -> None:
    times = admit(Gcra(rate, burst), gaps)

    for first in range(len(times)):
        for last in range(first, len(times)):
            allowed = burst + rate * (times[last] - times[first])
            assert last - first + 1 <= allowed + 1e-6


@given(
    rate=st.floats(0.5, 1000),
    gaps=st.lists(st.sampled_from([0.0, 0.001, 0.05, 1.0]), min_size=2, max_size=150),
)
def test_leaky_bucket_never_sends_closer_than_its_interval(rate: float, gaps: list[float]) -> None:
    limiter = LeakyBucketConfig(algorithm="leaky_bucket", leak_rps=rate).build()

    assert all(b - a >= 1 / rate - 1e-9 for a, b in pairwise(admit(limiter, gaps)))


def test_token_bucket_allows_a_burst_then_the_refill_rate() -> None:
    times = admit(Gcra(rate_rps=10, burst=5), [0.0] * 25)

    assert times[:5] == [0.0] * 5
    assert times[-1] == pytest.approx(2.0)


def test_idle_time_refills_the_bucket_only_up_to_its_capacity() -> None:
    times = admit(Gcra(rate_rps=10, burst=3), [0.0, 0.0, 0.0, 100.0, 0.0, 0.0, 0.0])

    assert times[3:6] == [100.0] * 3
    assert times[6] == pytest.approx(100.1)


@pytest.mark.parametrize(("rate", "burst"), [(0, 1), (-1, 1), (float("nan"), 1), (1, 0)])
def test_invalid_limits_are_rejected(rate: float, burst: int) -> None:
    with pytest.raises(ValueError, match="require"):
        Gcra(rate, burst)


async def test_leaky_bucket_delivers_its_rate_on_a_real_clock() -> None:
    """Regression: late timers cost 40% of the rate at 1000/s, as spacing forbids catching up."""
    clock = MonotonicClock(timer_slack_s=0.002)
    gate = RateGate(Gcra(rate_rps=1000, burst=1), clock)
    sent: list[float] = []
    while len(sent) < 500:
        await gate.ready()
        gate.consume()
        sent.append(clock.now())
    gaps = sorted(b - a for a, b in pairwise(sent))

    # The median, so that a pause of the test machine cannot fail the test.
    assert 0.0009 < gaps[len(gaps) // 2] < 0.0011


async def run_gated(
    limiter: Gcra, jobs: int, policy: OverloadPolicy
) -> tuple[list[float], list[Outcome]]:
    clock = VirtualClock()
    sent: list[float] = []
    outcomes: list[Outcome] = []

    async def handle(job: Job) -> Outcome:
        sent.append(clock.now())
        return Outcome(job, Origin.SERVER)

    async def source() -> AsyncIterator[Job]:
        for index in range(jobs):
            yield Job(index, 0.0, 0.0)

    executor = Executor(
        handle,
        outcomes.append,
        concurrency=4,
        max_in_flight=10,
        policy=policy,
        gate=RateGate(limiter, clock),
    )
    await executor.run(source(), stop=asyncio.Event(), force=asyncio.Event(), drain_timeout_s=5)
    return sent, outcomes


async def test_executor_sends_no_faster_than_the_limiter() -> None:
    sent, _ = await run_gated(Gcra(rate_rps=10, burst=2), 30, OverloadPolicy.BLOCK)

    assert len(sent) == 30
    assert sent[:2] == [0.0, 0.0]
    assert all(b - a >= 0.1 - 1e-9 for a, b in pairwise(sent[1:]))
    assert sent[-1] == pytest.approx(2.8)


async def test_jobs_waiting_for_the_limiter_can_still_be_dropped() -> None:
    _, outcomes = await run_gated(Gcra(rate_rps=10, burst=1), 30, OverloadPolicy.DROP_OLDEST)
    sent = [o.job.endpoint for o in outcomes if o.origin is Origin.SERVER]

    assert len(outcomes) == 30
    assert sent == list(range(20, 30))  # the newest ones, none held back by a worker
