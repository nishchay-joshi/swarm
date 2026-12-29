import asyncio
import json
from types import TracebackType
from typing import Any, Self

import pytest

from trafficlab.config import Config, Overrides, parse_config
from trafficlab.engine.requests import build_requests
from trafficlab.engine.runner import run_test
from trafficlab.engine.safety import needs_confirmation
from trafficlab.errors import ConfigError
from trafficlab.reporting import build_report
from trafficlab.transport.base import Request, Response


class FakeBackend:
    """Answers after a fixed delay and records how many requests overlap."""

    def __init__(self, delay_s: float) -> None:
        self.delay_s = delay_s
        self.active = 0
        self.peak = 0

    def __call__(self, max_connections: int) -> Self:
        return self

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        pass

    async def send(self, request: Request) -> Response:
        self.active += 1
        self.peak = max(self.peak, self.active)
        await asyncio.sleep(self.delay_s)
        self.active -= 1
        return Response(200, 2)


def make_config(users: dict[str, Any], *, url: str = "http://localhost", **extra: Any) -> Config:
    data: dict[str, Any] = {
        "target": {"base_url": url},
        "test": {"duration_s": 1.5, "concurrency": 50, **extra.pop("test", {})},
        "workload": {
            "seed": 1,
            "virtual_users": users,
            "endpoints": [{"path": "/"}],
            **extra.pop("workload", {}),
        },
        **extra,
    }
    return parse_config(json.dumps(data))


async def execute(config: Config, backend: FakeBackend) -> dict[str, Any]:
    result = await run_test(
        config,
        build_requests(config, {}),
        stop=asyncio.Event(),
        force=asyncio.Event(),
        transport_factory=backend,
    )
    return build_report(config, result)


@pytest.mark.parametrize("distribution", ["fixed", "exponential"])
async def test_active_users_never_exceed_the_count(distribution: str) -> None:
    backend = FakeBackend(0.02)
    config = make_config({"count": 7, "think_time_s": 0.01, "think_distribution": distribution})

    report = await execute(config, backend)

    summary = report["summary"]
    assert backend.peak <= 7
    assert summary["offered"] == summary["successful"] > 100
    assert summary["dropped"] == summary["unreleased"] == 0
    assert Config.model_validate(report["config"]) == config


async def test_a_slower_backend_slows_the_users_down() -> None:
    fast = await execute(make_config({"count": 10, "think_time_s": 0.05}), FakeBackend(0.01))
    slow = await execute(make_config({"count": 10, "think_time_s": 0.05}), FakeBackend(0.2))

    # Little's law: at most 10 / (0.05 + 0.2) = 40 per second.
    assert slow["summary"]["throughput_rps"] <= 41
    assert fast["summary"]["throughput_rps"] > 2 * slow["summary"]["throughput_rps"]


async def test_users_beyond_the_concurrency_wait_in_the_queue() -> None:
    backend = FakeBackend(0.05)
    config = make_config(
        {"count": 20, "think_time_s": 0}, test={"concurrency": 5, "max_in_flight": 20}
    )

    report = await execute(config, backend)

    assert backend.peak == 5
    assert report["load"]["queue_mean"] > 10
    assert report["summary"]["dropped"] == 0


async def test_the_safety_ceiling_is_enforced_while_running() -> None:
    config = make_config({"count": 50, "think_time_s": 0}, safety={"max_rate_rps": 100})

    report = await execute(config, FakeBackend(0))

    # 100/s for 1.5 s, a burst of 5 and up to 50 still queued at the end.
    assert report["summary"]["offered"] <= 150 + 5 + 50 + 1


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ({"test": {"rate_rps": 5}}, "rate_rps"),
        ({"workload": {"profile": {"type": "ramp_up"}}}, "profile"),
        ({"workload": {"arrivals": "poisson"}}, "arrivals"),
        ({"test": {"concurrency": 1}}, "max_in_flight"),
        ({"rate_limiter": {"algorithm": "leaky_bucket", "leak_rps": 5000}}, "max_rate_rps"),
    ],
)
def test_conflicting_settings_are_rejected(extra: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        make_config({"count": 10}, **extra)


def test_rate_option_is_rejected_for_virtual_users() -> None:
    text = (
        "target: {base_url: 'http://localhost'}\n"
        "workload: {virtual_users: {count: 2}, endpoints: [{path: /}]}"
    )

    with pytest.raises(ConfigError, match="rate_rps"):
        parse_config(text, Overrides(rate_rps=10))


def test_remote_targets_always_need_confirmation() -> None:
    assert needs_confirmation(make_config({"count": 1}, url="http://example.com"))
    assert not needs_confirmation(make_config({"count": 1}))
