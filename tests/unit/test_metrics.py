import math
import random
import time

from hypothesis import given
from hypothesis import strategies as st

from trafficlab.metrics import LatencyHistogram, Recorder
from trafficlab.metrics.histogram import PERCENTILES
from trafficlab.models import Job, Origin, Outcome

durations = st.floats(min_value=0, max_value=3000)


def filled(values: list[float]) -> LatencyHistogram:
    histogram = LatencyHistogram()
    for value in values:
        histogram.record(value)
    return histogram


def test_percentiles_are_within_a_tenth_of_a_percent_on_a_million_samples() -> None:
    rng = random.Random(1)
    values = [0.001 + rng.lognormvariate(-4, 1) for _ in range(1_000_000)]
    histogram = filled(values)
    values.sort()

    for percentile in PERCENTILES:
        exact_ms = values[math.ceil(percentile / 100 * len(values)) - 1] * 1000
        estimate = histogram.percentile_ms(percentile)
        assert estimate is not None
        assert math.isclose(estimate, exact_ms, rel_tol=0.001, abs_tol=0.002)


@given(st.lists(durations, max_size=100), st.lists(durations, max_size=100))
def test_merging_equals_recording_together(first: list[float], second: list[float]) -> None:
    merged = filled(first)
    merged.merge(filled(second))

    assert merged.summary() == filled(first + second).summary()
    assert merged.buckets() == filled(first + second).buckets()


@given(st.lists(st.floats(min_value=-10, max_value=1e7), min_size=1, max_size=100))
def test_statistics_stay_ordered_for_any_input(values: list[float]) -> None:
    summary = filled(values).summary()
    ordered = [summary["min_ms"], *(summary[f"p{p:g}_ms"] for p in PERCENTILES), summary["max_ms"]]

    assert ordered == sorted(ordered)
    assert summary["min_ms"] <= summary["mean_ms"] <= summary["max_ms"]
    assert sum(int(b["count"] or 0) for b in filled(values).buckets()) == len(values)


def test_closing_an_interval_does_not_stall_the_event_loop() -> None:
    """Regression: allocating and querying dense histograms blocked it for 8 ms a second."""
    recorder = Recorder(endpoints=1, measure_from=0)
    timings = []
    for second in range(1, 21):
        for index in range(2_000):
            started = second - 1 + index / 2_000
            job = Job(0, started, started)
            finished = started + 0.01 + index / 50_000
            recorder.record(Outcome(job, Origin.SERVER, started, finished, 200, success=True))
        before = time.perf_counter()
        recorder.tick(second, 0, 0)
        timings.append(time.perf_counter() - before)

    assert sorted(timings)[len(timings) // 2] < 0.002


def test_reported_bands_are_fine_enough_to_show_a_shape() -> None:
    """Regression: with 1-2-5 bands, latencies from 20 to 70 ms filled only 3 of them."""
    bands = filled([ms / 1000 for ms in range(20, 71)]).buckets()

    assert len(bands) >= 10


def test_bucket_count_is_bounded() -> None:
    rng = random.Random(1)
    histogram = filled([10 ** rng.uniform(-6, 3.5) for _ in range(200_000)])

    assert len(histogram._counts) <= 24_000


def test_low_sample_percentiles_are_flagged() -> None:
    assert filled([0.1] * 10_000).summary()["low_sample_percentiles"] == []
    assert filled([0.1] * 9_999).summary()["low_sample_percentiles"] == ["p99.9"]
    assert filled([]).summary()["p99_ms"] is None


def outcome(origin: Origin, intended: float = 1.0, **extra: object) -> Outcome:
    job = Job(0, intended, intended + 0.001)
    if origin in (Origin.DROPPED, Origin.CANCELLED):
        return Outcome(job, origin)
    return Outcome(job, origin, intended + 0.01, intended + 0.11, **extra)  # type: ignore[arg-type]


def test_counts_are_consistent_and_warmup_is_ignored() -> None:
    recorder = Recorder(endpoints=1, measure_from=1.0)
    recorder.record(outcome(Origin.SERVER, intended=0.5, success=True))
    recorder.record(outcome(Origin.SERVER, status=200, success=True))
    recorder.record(outcome(Origin.SERVER, status=500))
    recorder.record(outcome(Origin.TRANSPORT, error_kind="connect"))
    recorder.record(outcome(Origin.CLIENT_TIMEOUT, error_kind="timeout"))
    recorder.record(outcome(Origin.DROPPED))
    recorder.record(outcome(Origin.CANCELLED))
    totals = recorder.totals

    assert (totals.offered, totals.successful, totals.failed) == (6, 1, 3)
    assert totals.offered == totals.completed + totals.dropped + totals.cancelled
    assert recorder.status_codes == {200: 1, 500: 1}
    # Transport failures are excluded from latency; latency starts at the intended time.
    assert recorder.latency.count == 3
    assert math.isclose(recorder.latency.summary()["min_ms"], 110, rel_tol=0.001)
    assert math.isclose(recorder.service_time.summary()["min_ms"], 100, rel_tol=0.001)


def test_timeline_rows_cover_only_their_own_interval() -> None:
    recorder = Recorder(endpoints=1, measure_from=1.0)
    recorder.record(outcome(Origin.SERVER, success=True))
    first = recorder.tick(2.0, in_flight=1, queued=0)
    second = recorder.tick(3.0, in_flight=0, queued=0)

    assert first is not None
    assert second is not None
    assert (first.completed, second.completed, second.p99_ms) == (1, 0, None)
    assert recorder.tick(3.0, 0, 0) is None
