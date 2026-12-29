import asyncio
from collections import Counter
from collections.abc import AsyncIterator

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from trafficlab.config.models import OverloadPolicy
from trafficlab.engine.executor import Executor
from trafficlab.models import Job, Origin, Outcome


async def source(count: int, yield_every: int = 1) -> AsyncIterator[Job]:
    for index in range(count):
        if index % yield_every == 0:
            await asyncio.sleep(0)
        yield Job(index, 0.0, 0.0)


@settings(deadline=None)
@given(
    count=st.integers(0, 200),
    concurrency=st.integers(1, 8),
    extra=st.integers(0, 8),
    policy=st.sampled_from(OverloadPolicy),
    service=st.integers(0, 5),
    yield_every=st.integers(1, 20),
)
def test_limits_hold_and_every_job_is_accounted_for(
    count: int,
    concurrency: int,
    extra: int,
    policy: OverloadPolicy,
    service: int,
    yield_every: int,
) -> None:
    outcomes: list[Outcome] = []
    running = peak_running = peak_admitted = 0

    async def scenario() -> None:
        async def handle(job: Job) -> Outcome:
            nonlocal running, peak_running, peak_admitted
            running += 1
            peak_running = max(peak_running, running)
            peak_admitted = max(peak_admitted, executor.busy + executor.queued)
            for _ in range(service):
                await asyncio.sleep(0)
            running -= 1
            return Outcome(job, Origin.SERVER)

        executor = Executor(
            handle,
            outcomes.append,
            concurrency=concurrency,
            max_in_flight=concurrency + extra,
            policy=policy,
        )
        await executor.run(
            source(count, yield_every),
            stop=asyncio.Event(),
            force=asyncio.Event(),
            drain_timeout_s=30,
        )
        assert asyncio.all_tasks() == {asyncio.current_task()}

    asyncio.run(scenario())

    assert peak_running <= concurrency
    assert peak_admitted <= concurrency + extra
    assert sorted(o.job.endpoint for o in outcomes) == list(range(count))
    if policy is OverloadPolicy.BLOCK:
        assert all(o.origin is Origin.SERVER for o in outcomes)


async def run_until_stopped(policy: OverloadPolicy, force_now: bool) -> Counter[Origin]:
    outcomes: list[Outcome] = []
    stop, force = asyncio.Event(), asyncio.Event()

    async def hang(job: Job) -> Outcome:
        stop.set()
        if force_now:
            force.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    executor = Executor(hang, outcomes.append, concurrency=2, max_in_flight=4, policy=policy)
    async with asyncio.timeout(5):
        await executor.run(
            source(100),
            stop=stop,
            force=force,
            drain_timeout_s=60 if force_now else 0.01,
        )
    assert asyncio.all_tasks() == {asyncio.current_task()}
    return Counter(o.origin for o in outcomes)


@pytest.mark.parametrize("policy", list(OverloadPolicy))
@pytest.mark.parametrize("force_now", [False, True])
async def test_stop_cancels_unfinished_work(policy: OverloadPolicy, force_now: bool) -> None:
    counts = await run_until_stopped(policy, force_now)

    assert counts[Origin.CANCELLED] >= 1
    assert set(counts) <= {Origin.CANCELLED, Origin.DROPPED}


async def test_drop_oldest_keeps_the_newest_jobs() -> None:
    outcomes: list[Outcome] = []
    release = asyncio.Event()

    async def handle(job: Job) -> Outcome:
        await release.wait()
        return Outcome(job, Origin.SERVER)

    async def jobs() -> AsyncIterator[Job]:
        for index in range(6):
            yield Job(index, 0.0, 0.0)
            await asyncio.sleep(0)
        release.set()

    executor = Executor(
        handle,
        outcomes.append,
        concurrency=1,
        max_in_flight=3,
        policy=OverloadPolicy.DROP_OLDEST,
    )
    await executor.run(jobs(), stop=asyncio.Event(), force=asyncio.Event(), drain_timeout_s=5)

    assert [o.job.endpoint for o in outcomes if o.origin is Origin.SERVER] == [0, 4, 5]


async def test_a_bug_in_the_handler_is_not_swallowed() -> None:
    async def broken(job: Job) -> Outcome:
        raise ZeroDivisionError

    executor = Executor(
        broken,
        lambda _: None,
        concurrency=2,
        max_in_flight=2,
        policy=OverloadPolicy.DROP_NEW,
    )
    with pytest.raises(ExceptionGroup) as caught:
        await executor.run(
            source(5), stop=asyncio.Event(), force=asyncio.Event(), drain_timeout_s=1
        )

    assert caught.group_contains(ZeroDivisionError)


async def test_queue_depth_does_not_count_shutdown_markers() -> None:
    """Regression: the markers that stop workers were reported as waiting requests."""
    depths: list[int] = []

    async def handle(job: Job) -> Outcome:
        for _ in range(3):
            await asyncio.sleep(0)
            depths.append(executor.queued)
        return Outcome(job, Origin.SERVER)

    executor = Executor(
        handle, lambda _: None, concurrency=4, max_in_flight=4, policy=OverloadPolicy.BLOCK
    )
    await executor.run(source(1), stop=asyncio.Event(), force=asyncio.Event(), drain_timeout_s=5)

    assert max(depths) == 0
