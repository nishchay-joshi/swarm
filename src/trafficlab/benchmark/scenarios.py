"""What the benchmark runs, grouped in layers so that network cost is kept apart."""

from dataclasses import dataclass, field
from typing import Any

DELAY_MS = 50
NO_NETWORK = ("null", "features")


@dataclass(frozen=True)
class Scenario:
    label: str
    rate: float | None
    concurrency: int = 100
    workload: dict[str, Any] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)
    dashboard: bool = False


FEATURE_RATE = 10_000
BURSTS = {"type": "bursty", "high_rps": 15_000, "high_s": 0.5, "low_s": 0.5}
SPIKE = {"type": "spike", "peak_rps": 15_000, "start_s": 0.5, "length_s": 0.5}
CUSTOM = {
    "type": "custom",
    "points": [{"at_s": 0, "multiplier": 1}, {"at_s": 1, "multiplier": 3}],
}
LATENCY = {"probability": 0.05, "delay_ms": 5, "distribution": "lognormal"}
SCENARIOS: dict[str, list[Scenario]] = {
    "null": [
        *[Scenario(f"{r} rps", r) for r in (1_000, 5_000, 10_000, 20_000, 40_000)],
        Scenario("80000 rps, over capacity", 80_000),
        Scenario("80000 rps, live dashboard", 80_000, dashboard=True),
    ],
    # Same offered rate (except where noted), so that CPU use shows what each feature costs.
    "features": [
        Scenario("constant", FEATURE_RATE),
        Scenario("constant, live dashboard", FEATURE_RATE, dashboard=True),
        Scenario("poisson", FEATURE_RATE, workload={"arrivals": "poisson"}),
        Scenario("ramp_up (mean 5000)", FEATURE_RATE, workload={"profile": {"type": "ramp_up"}}),
        Scenario(
            "ramp_down (mean 5000)", FEATURE_RATE, workload={"profile": {"type": "ramp_down"}}
        ),
        Scenario("spike 5000/15000", 5_000, workload={"profile": SPIKE}),
        Scenario("custom 5000/15000", 5_000, workload={"profile": CUSTOM}),
        Scenario("bursty 5000/15000", 5_000, workload={"profile": BURSTS}),
        Scenario(
            "injection on",
            FEATURE_RATE,
            extra={"failure_injection": {"http_error_probability": 0.05, "latency": LATENCY}},
        ),
        Scenario(
            "token bucket, not limiting",
            FEATURE_RATE,
            extra={
                "rate_limiter": {
                    "algorithm": "token_bucket",
                    "capacity": 1_000,
                    "refill_rps": 20_000,
                }
            },
        ),
        Scenario(
            "leaky bucket 1000",
            2_000,
            extra={"rate_limiter": {"algorithm": "leaky_bucket", "leak_rps": 1_000}},
        ),
        Scenario(
            "1000 virtual users",
            None,
            concurrency=1_000,
            workload={"virtual_users": {"count": 1_000, "think_time_s": 0.1}},
        ),
    ],
    "loopback": [
        *[
            Scenario(f"{r} rps {a}", r, workload={"arrivals": a})
            for r in (500, 2_000)
            for a in ("uniform", "poisson")
        ],
        *[Scenario(f"{r} rps", r) for r in (3_000, 5_000, 10_000)],
        *[Scenario(f"overload c={c}", 20_000, c) for c in (10, 100, 500, 1_000)],
    ],
    "delayed": [Scenario(f"c={c}", 20_000, c) for c in (10, 100, 500, 1_000)],
}
