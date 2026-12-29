import asyncio
import math
import random
from collections import Counter
from typing import Any

import pytest

from tests.conftest import VirtualClock
from trafficlab.failures import FailureInjectionConfig, FaultPlanner, injecting_handler
from trafficlab.metrics import Recorder
from trafficlab.models import Fault, FaultKind, Job, Origin, Outcome

TRIALS = 100_000


def planner(seed: int = 1, **settings: Any) -> FaultPlanner:
    return FaultPlanner(FailureInjectionConfig.model_validate(settings), random.Random(seed))


def test_fault_frequencies_match_their_probabilities() -> None:
    settings: dict[str, Any] = {
        "request_failure_probability": 0.02,
        "timeout_probability": 0.01,
        "connection_error_probability": 0.03,
        "http_error_probability": 0.05,
        "latency": {"probability": 0.1, "delay_ms": 5},
    }
    plan = planner(**settings).plan
    counts = Counter(fault.kind for _ in range(TRIALS) if (fault := plan(0)))

    expected = {
        FaultKind.REQUEST_FAILURE: 0.02,
        FaultKind.TIMEOUT: 0.01,
        FaultKind.CONNECTION_ERROR: 0.03,
        FaultKind.HTTP_ERROR: 0.05,
        FaultKind.LATENCY: 0.1 * (1 - 0.11),  # only requests that are not made to fail
    }
    for kind, p in expected.items():
        assert abs(counts[kind] - TRIALS * p) < 3 * math.sqrt(TRIALS * p * (1 - p)), kind


def test_certain_and_impossible_faults() -> None:
    always = planner(http_error_probability=1, http_error_statuses=[503]).plan
    never = planner().plan

    assert all(always(0) == Fault(FaultKind.HTTP_ERROR, status=503) for _ in range(1000))
    assert all(never(0) is None for _ in range(1000))


def test_same_seed_plans_the_same_faults() -> None:
    settings: dict[str, Any] = {
        "timeout_probability": 0.3,
        "latency": {"probability": 0.5, "delay_ms": 5},
    }
    first, second, other = (planner(seed, **settings) for seed in (1, 1, 2))
    runs = [[p.plan(0) for _ in range(200)] for p in (first, second, other)]

    assert runs[0] == runs[1] != runs[2]


@pytest.mark.parametrize(
    ("distribution", "p50", "p99"),
    [
        ("fixed", 100, 100),
        ("lognormal", 100, 100 * math.exp(2.3263)),  # sigma 1
        ("pareto", 100 * 2 ** (1 / 1.5), 100 * 100 ** (1 / 1.5)),  # alpha 1.5
    ],
)
def test_delay_distributions_have_the_documented_shape(
    distribution: str, p50: float, p99: float
) -> None:
    latency = {"probability": 1, "delay_ms": 100, "distribution": distribution}
    plan = planner(latency=latency).plan
    faults = [plan(0) for _ in range(TRIALS)]
    delays = sorted(fault.delay_s * 1000 for fault in faults if fault)

    assert delays[TRIALS // 2] == pytest.approx(p50, rel=0.03)
    assert delays[TRIALS * 99 // 100] == pytest.approx(p99, rel=0.06)
    assert delays[-1] <= 10_000


def test_latency_spikes_come_at_the_end_of_each_cycle_and_not_in_warmup() -> None:
    plan = planner(latency_spikes={"every_s": 10, "length_s": 2, "delay_ms": 300}).plan
    delayed = [t for t in range(-10, 30) if plan(t)]

    assert delayed == [8, 9, 18, 19, 28, 29]


@pytest.mark.parametrize(
    "settings",
    [
        {"timeout_probability": 1.1},
        {"timeout_probability": 0.6, "http_error_probability": 0.6},
        {"http_error_statuses": [200]},
        {"http_error_statuses": []},
        {"latency": {"probability": 1, "delay_ms": 5, "shape": 2}},
        {"latency": {"probability": 1, "delay_ms": 20_000}},
        {"latency_spikes": {"every_s": 5, "length_s": 5, "delay_ms": 1}},
    ],
)
def test_invalid_settings_are_rejected(settings: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="validation error"):
        FailureInjectionConfig.model_validate(settings)


async def test_injected_faults_stay_out_of_every_backend_figure() -> None:
    clock = VirtualClock()
    sent = 0

    async def send(job: Job) -> Outcome:
        nonlocal sent
        sent += 1
        started = clock.now()
        await clock.sleep_until(started + 0.01)
        return Outcome(job, Origin.SERVER, started, clock.now(), 200, success=True)

    handle = injecting_handler(send, [2.0], clock)
    recorder = Recorder(endpoints=1, measure_from=0)
    faults = [
        None,
        Fault(FaultKind.LATENCY, delay_s=0.5),
        Fault(FaultKind.TIMEOUT),
        Fault(FaultKind.CONNECTION_ERROR),
        Fault(FaultKind.REQUEST_FAILURE),
        Fault(FaultKind.HTTP_ERROR, status=503),
    ]
    for fault in faults:
        recorder.record(await handle(Job(0, clock.now(), clock.now(), fault)))
        await asyncio.sleep(0)

    totals = recorder.totals
    assert sent == 2
    assert (totals.offered, totals.successful, totals.failed, totals.injected) == (6, 2, 0, 4)
    assert not recorder.error_kinds
    assert recorder.status_codes == {200: 2}
    assert recorder.injected_kinds == {
        "timeout": 1,
        "connection_error": 1,
        "request_failure": 1,
        "http_503": 1,
    }
    for backend in (recorder.latency, recorder.service_time):
        assert backend.count == 2
        assert backend.summary()["max_ms"] == pytest.approx(10, rel=0.01)
    assert recorder.experienced.count == 3  # both responses and the injected timeout
    assert recorder.experienced.summary()["max_ms"] == pytest.approx(2000)
