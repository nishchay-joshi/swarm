import pytest
from hypothesis import given
from hypothesis import strategies as st

from trafficlab.metrics import LoadGauge


def test_averages_are_weighted_by_time() -> None:
    gauge = LoadGauge(max_in_flight=4, queue_capacity=2, measure_from=10)
    gauge.update(10, 2, 0)
    gauge.update(13, 2, 2)  # 3 s at 2 in flight, empty queue
    gauge.update(14, 1, 0)  # 1 s completely full
    gauge.close(20)  # 6 s at 1 in flight
    gauge.update(30, 4, 4)  # draining: ignored

    assert gauge.summary() == {
        "queue_capacity": 2,
        "queue_mean": pytest.approx(0.2),
        "queue_peak": 2,
        "in_flight_mean": pytest.approx(1.4),
        "in_flight_peak": 2,
        "saturated_s": pytest.approx(1),
        "saturated_fraction": pytest.approx(0.1),
    }


def test_warmup_is_excluded_but_its_final_state_carries_over() -> None:
    gauge = LoadGauge(max_in_flight=10, queue_capacity=5, measure_from=10)
    gauge.update(1, 5, 5)
    gauge.update(5, 3, 1)
    gauge.close(12)

    summary = gauge.summary()
    assert (summary["in_flight_mean"], summary["queue_peak"], summary["saturated_s"]) == (3, 1, 0)


def test_an_empty_window_has_no_division_by_zero() -> None:
    gauge = LoadGauge(1, 0, 10)
    gauge.close(5)

    assert gauge.summary()["saturated_fraction"] == 0


@given(
    st.lists(st.tuples(st.floats(0, 10), st.integers(0, 5), st.integers(0, 5)), max_size=50),
)
def test_figures_stay_within_their_bounds(changes: list[tuple[float, int, int]]) -> None:
    gauge = LoadGauge(max_in_flight=10, queue_capacity=5, measure_from=3)
    now = 0.0
    for gap, in_flight, queued in changes:
        now += gap
        gauge.update(now, in_flight, queued)
    gauge.close(now + 1)

    summary = gauge.summary()
    assert 0 <= summary["queue_mean"] <= summary["queue_peak"] + 1e-9 <= 5 + 1e-9
    assert 0 <= summary["in_flight_mean"] <= summary["in_flight_peak"] + 1e-9
    assert 0 <= summary["saturated_fraction"] <= 1
