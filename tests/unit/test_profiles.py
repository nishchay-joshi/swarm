import json
import math
import random
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from trafficlab.config import Config, parse_config
from trafficlab.config.models import ArrivalProcess
from trafficlab.engine.scheduler import arrival_offsets
from trafficlab.errors import ConfigError
from trafficlab.workloads import Segment


def load(profile: dict[str, Any], rate: float = 100, duration: float = 20, **test: Any) -> Config:
    return parse_config(
        json.dumps(
            {
                "target": {"base_url": "http://localhost"},
                "test": {"rate_rps": rate, "duration_s": duration, **test},
                "workload": {"profile": profile, "endpoints": [{"path": "/"}]},
            }
        )
    )


def due_by(segments: list[Segment], time: float) -> float:
    """Expected arrivals up to ``time``, by numerical integration (independent of the code)."""
    total, start = 0.0, 0.0
    for segment in segments:
        length = min(max(time - start, 0.0), segment.duration_s)
        slope = (segment.end_rps - segment.start_rps) / segment.duration_s
        total += (segment.start_rps + slope * length / 2) * length
        start += segment.duration_s
    return total


PROFILES: list[dict[str, Any]] = [
    {"type": "constant"},
    {"type": "ramp_up"},
    {"type": "ramp_up", "from_rps": 20, "ramp_s": 5},
    {"type": "ramp_down"},
    {"type": "ramp_down", "to_rps": 20, "ramp_s": 5},
    {"type": "spike", "peak_rps": 500, "start_s": 4.5, "length_s": 3},
    {"type": "bursty", "high_rps": 400, "high_s": 1.5, "low_s": 2.25},
    {
        "type": "custom",
        "points": [
            {"at_s": 0, "multiplier": 0},
            {"at_s": 5, "multiplier": 2},
            {"at_s": 5, "multiplier": 0.5},
            {"at_s": 12.5, "multiplier": 1},
        ],
    },
]


def custom(*points: tuple[float, float]) -> dict[str, Any]:
    return {"type": "custom", "points": [{"at_s": t, "multiplier": m} for t, m in points]}


@pytest.mark.parametrize("profile", PROFILES, ids=str)
def test_every_profile_fills_the_duration_and_matches_its_rate_each_second(
    profile: dict[str, Any],
) -> None:
    segments = load(profile).segments()
    times = list(arrival_offsets(segments, ArrivalProcess.UNIFORM, random.Random(1)))

    assert math.isclose(sum(s.duration_s for s in segments), 20)
    for second in range(20):
        actual = sum(second <= t < second + 1 for t in times)
        expected = due_by(segments, second + 1) - due_by(segments, second)
        assert abs(actual - expected) <= 1 + 1e-6, second


def test_ramp_up_rises_then_holds() -> None:
    assert load({"type": "ramp_up", "from_rps": 20, "ramp_s": 5}).segments() == [
        Segment(5, 20, 100),
        Segment(15, 100, 100),
    ]


def test_ramp_down_holds_then_falls() -> None:
    assert load({"type": "ramp_down", "to_rps": 20, "ramp_s": 5}).segments() == [
        Segment(15, 100, 100),
        Segment(5, 100, 20),
    ]


def test_bursty_alternates_and_is_cut_at_the_duration() -> None:
    profile = {"type": "bursty", "high_rps": 400, "high_s": 3, "low_s": 6}

    assert load(profile).segments() == [
        Segment(6, 100, 100),
        Segment(3, 400, 400),
        Segment(6, 100, 100),
        Segment(3, 400, 400),
        Segment(2, 100, 100),
    ]


@given(st.floats(0.1, 10), st.floats(0.1, 10), st.floats(10.1, 100))
def test_bursty_always_fills_the_duration(high: float, low: float, duration: float) -> None:
    profile = {"type": "bursty", "high_rps": 400, "high_s": high, "low_s": low}
    segments = load(profile, duration=duration).segments()

    assert math.isclose(sum(s.duration_s for s in segments), duration)
    assert all(s.duration_s > 0 for s in segments)


def test_custom_schedule_interpolates_jumps_and_holds_the_last_level() -> None:
    assert load(custom((0, 0), (5, 2), (5, 0.5))).segments() == [
        Segment(5, 0, 200),
        Segment(15, 50, 50),
    ]


def test_rate_override_scales_a_custom_schedule() -> None:
    assert load(custom((0, 1), (10, 3)), rate=50).peak_rps() == 150


@pytest.mark.parametrize("start", [0, 17])
def test_a_spike_at_either_edge_leaves_no_empty_segment(start: float) -> None:
    config = load({"type": "spike", "peak_rps": 500, "start_s": start, "length_s": 3})

    assert len(config.segments()) == 2
    assert config.peak_rps() == 500


@pytest.mark.parametrize(
    ("profile", "message"),
    [
        ({"type": "zigzag"}, "profile"),
        ({"type": "ramp_up", "from_rps": 100}, "from_rps"),
        ({"type": "ramp_down", "to_rps": 200}, "to_rps"),
        ({"type": "ramp_up", "ramp_s": 21}, "ramp_s"),
        ({"type": "ramp_up", "to_rps": 1}, "to_rps"),
        ({"type": "spike", "start_s": 1, "length_s": 1}, "peak_rps"),
        ({"type": "spike", "peak_rps": 50, "start_s": 1, "length_s": 1}, "peak_rps"),
        ({"type": "spike", "peak_rps": 500, "start_s": 15, "length_s": 6}, "within"),
        ({"type": "bursty", "high_rps": 50, "high_s": 1, "low_s": 1}, "high_rps"),
        ({"type": "bursty", "high_rps": 400, "high_s": 1, "low_s": 20}, "low_s"),
        ({"type": "bursty", "high_rps": 400, "high_s": 0.01, "low_s": 1}, "high_s"),
        (custom(), "points"),
        (custom((1, 1)), "at_s: 0"),
        (custom((0, 1), (5, 1), (4, 1)), "in order"),
        (custom((0, 0), (5, 0)), "multiplier"),
        (custom((0, 1), (21, 1)), "within"),
        (custom((0, 1), (5, 20)), "max_rate_rps"),
        ({"type": "spike", "peak_rps": 5000, "start_s": 1, "length_s": 1}, "max_rate_rps"),
    ],
)
def test_settings_that_do_not_fit_are_rejected(profile: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        load(profile)
