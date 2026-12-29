import asyncio
import json
import threading
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from tests.conftest import Server
from trafficlab.cli import app
from trafficlab.config import Config, parse_config
from trafficlab.engine.requests import build_requests
from trafficlab.engine.runner import run_test
from trafficlab.engine.safety import needs_confirmation
from trafficlab.reporting import build_report


def make_config(
    url: str,
    endpoints: list[dict[str, Any]],
    *,
    rate_limiter: dict[str, Any] | None = None,
    overload: str = "drop_new",
    failure_injection: dict[str, Any] | None = None,
    **test: Any,
) -> Config:
    settings = {"duration_s": 1, "rate_rps": 100, "concurrency": 5, **test}
    return parse_config(
        json.dumps(
            {
                "target": {"base_url": url},
                "test": settings,
                "workload": {"seed": 1, "endpoints": endpoints},
                "rate_limiter": rate_limiter,
                "queue": {"overload": overload},
                "failure_injection": failure_injection,
            }
        )
    )


async def execute(config: Config, stop_after: float | None = None) -> dict[str, Any]:
    stop = asyncio.Event()
    if stop_after is not None:
        asyncio.get_running_loop().call_later(stop_after, stop.set)
    result = await run_test(config, build_requests(config, {}), stop=stop, force=asyncio.Event())
    return build_report(config, result)


async def test_mixed_workload_is_counted_and_reported(server: Server) -> None:
    config = make_config(
        server.url,
        [{"path": "/a", "weight": 3}, {"path": "/status/500", "method": "POST"}],
        duration_s=1.5,
        warmup_s=0.5,
        max_in_flight=1000,  # a pause of the test machine must delay requests, not drop them
    )

    report = await execute(config)

    summary = report["summary"]
    hits = Counter(path for _, path, *_ in server.seen)
    assert len(server.seen) == 200  # warmup requests are sent ...
    assert summary["offered"] == 150  # ... but not measured
    assert summary["successful"] + summary["unexpected_status"] == 150
    assert report["status_codes"]["500"] == summary["failed"]
    assert hits["/a"] > hits["/status/500"] > 0
    assert report["timeline"]
    assert sum(row["completed"] for row in report["timeline"]) == 150
    assert Config.model_validate(report["config"]) == config
    json.dumps(report, allow_nan=False)


async def test_slow_backend_shows_queueing_drops_and_respects_concurrency(server: Server) -> None:
    # Each request takes 0.5 s, so 2 workers can finish about 4 per second.
    config = make_config(server.url, [{"path": "/slow"}], concurrency=2, max_in_flight=4)

    report = await execute(config)

    summary = report["summary"]
    assert len(server.connections) <= 2
    assert summary["dropped"] > 80
    assert summary["offered"] == summary["completed"] + summary["dropped"] + summary["cancelled"]
    # Latency counts from the intended send time, so it includes the wait in the queue.
    assert report["latency"]["response"]["max_ms"] > 900
    assert report["latency"]["service_time"]["max_ms"] < 900


@pytest.mark.parametrize("policy", ["drop_new", "drop_oldest", "block"])
async def test_each_overload_policy_at_twice_capacity(server: Server, policy: str) -> None:
    # 5 workers at 50 ms each can finish 100/s; 200/s are offered.
    config = make_config(
        server.url,
        [{"path": "/delay/50"}],
        rate_rps=200,
        concurrency=5,
        max_in_flight=15,
        duration_s=1.5,
        overload=policy,
    )

    report = await execute(config)

    summary, load, latency = report["summary"], report["load"], report["latency"]
    assert load["admitted_peak"] == load["max_in_flight"] == 15
    assert load["in_flight_peak"] == 5
    assert load["queue_peak"] >= 10
    # The queue stays mostly full. (The time spent *completely* full is no use here: it depends
    # on how closely arrivals follow completions, so on the timer resolution.)
    assert load["queue_mean"] > 5
    assert load["saturated_fraction"] > 0.01
    assert any("full" in warning for warning in report["warnings"])
    if policy == "block":
        # Nothing is lost while the test runs; the excess shows up as scheduler lag.
        assert summary["dropped"] == 0
        assert latency["scheduler_lag"]["max_ms"] > 400
    else:
        assert summary["dropped"] > 80
        # The bounded queue bounds the wait: 10 places at 100/s.
        assert latency["queue_wait"]["p50_ms"] < 250


async def test_blocked_scheduling_ends_with_the_test_window(server: Server) -> None:
    """Regression: a 2 s test at five times capacity went on sending for 10 s."""
    config = make_config(
        server.url,
        [{"path": "/delay/50"}],
        rate_rps=200,
        concurrency=1,
        max_in_flight=2,
        overload="block",
    )
    started = asyncio.get_running_loop().time()

    report = await execute(config)

    assert asyncio.get_running_loop().time() - started < 5  # it used to need 10 s
    summary = report["summary"]
    assert summary["unreleased"] > 100
    assert summary["offered"] + summary["unreleased"] == 200
    assert any("never released" in warning for warning in report["warnings"])
    assert not any("generator" in warning for warning in report["warnings"])


async def test_token_bucket_limits_what_reaches_the_server(server: Server) -> None:
    config = make_config(
        server.url,
        [{"path": "/a"}],
        rate_rps=200,
        max_in_flight=1000,
        rate_limiter={"algorithm": "token_bucket", "capacity": 10, "refill_rps": 50},
    )

    report = await execute(config)

    # 200 requests at 50/s after a burst of 10 need at least 3.8 s.
    assert len(server.seen) == 200
    assert report["latency"]["queue_wait"]["max_ms"] > 2500
    assert report["latency"]["service_time"]["p50_ms"] < 500


async def test_injected_faults_never_reach_the_server_or_its_error_rate(server: Server) -> None:
    config = make_config(
        server.url,
        [{"path": "/a"}],
        max_in_flight=1000,
        failure_injection={
            "http_error_probability": 0.2,
            "connection_error_probability": 0.2,
            "latency": {"probability": 0.2, "delay_ms": 100},
        },
    )

    report = await execute(config)

    summary, injection = report["summary"], report["injection"]
    assert summary["offered"] == 100
    assert 0 < summary["injected"] == sum(injection["faults"].values()) < 80
    assert len(server.seen) == summary["successful"] == 100 - summary["injected"]
    assert summary["error_rate"] == 0
    assert report["status_codes"] == {"200": summary["successful"]}
    assert injection["delay"]["min_ms"] >= 99.9
    assert injection["experienced_latency"]["max_ms"] > 100
    assert Config.model_validate(report["config"]) == config


async def test_disabled_injection_does_nothing(server: Server) -> None:
    config = make_config(
        server.url,
        [{"path": "/a"}],
        duration_s=0.2,
        failure_injection={"enabled": False, "timeout_probability": 1},
    )

    report = await execute(config)

    assert report["summary"]["injected"] == 0
    assert report["summary"]["successful"] == 20


async def test_queue_can_use_all_of_max_in_flight_while_a_limiter_holds_it(server: Server) -> None:
    """Regression: the report gave the queue a capacity (here 5) that it could exceed."""
    config = make_config(
        server.url,
        [{"path": "/a"}],
        concurrency=5,
        max_in_flight=10,
        duration_s=0.5,
        timeout_s=0.2,
        rate_limiter={"algorithm": "token_bucket", "capacity": 1, "refill_rps": 5},
    )

    load = (await execute(config))["load"]

    assert load["queue_peak"] == load["admitted_peak"] == load["max_in_flight"] == 10


async def test_timeouts_are_counted(server: Server) -> None:
    config = make_config(server.url, [{"path": "/slow", "timeout_s": 0.05}], duration_s=0.3)

    report = await execute(config)

    assert report["summary"]["timeouts"] == report["summary"]["offered"] == 30
    assert report["summary"]["timeout_rate"] == 1


async def test_stopping_early_drains_and_leaves_no_tasks(server: Server) -> None:
    config = make_config(server.url, [{"path": "/a"}], duration_s=60)

    async with asyncio.timeout(10):
        report = await execute(config, stop_after=0.5)

    assert report["interrupted"]
    assert 0.3 < report["summary"]["window_s"] < 2
    assert report["summary"]["offered"] == report["summary"]["completed"]
    ours = [t for t in asyncio.all_tasks() if "trafficlab" in repr(t.get_coro())]
    assert not ours


@pytest.fixture
def threaded_server() -> Iterator[str]:
    """A server on its own loop, for tests that drive the synchronous CLI."""
    from aiohttp import web

    loop = asyncio.new_event_loop()
    application = web.Application()

    async def handle(request: web.Request) -> web.Response:
        return web.Response(text="ok")

    application.router.add_route("*", "/{tail:.*}", handle)
    runner = web.AppRunner(application, shutdown_timeout=0.1)
    loop.run_until_complete(runner.setup())
    loop.run_until_complete(web.TCPSite(runner, "127.0.0.1", 0).start())
    thread = threading.Thread(target=loop.run_forever)
    thread.start()
    yield f"http://127.0.0.1:{runner.addresses[0][1]}"
    loop.call_soon_threadsafe(loop.stop)
    thread.join()
    loop.run_until_complete(runner.cleanup())
    loop.close()


def test_cli_run_writes_a_report_without_secrets(
    threaded_server: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("API_TOKEN", "from-env-secret")
    workload = tmp_path / "w.yaml"
    workload.write_text(
        f"""
target:
  base_url: {threaded_server}
  headers: {{Authorization: "Bearer ${{API_TOKEN}}", X-Api-Key: literal-secret}}
workload:
  endpoints:
    - path: /a
      method: POST
      body: {{password: body-secret, pin: pin-secret, ref: "${{API_TOKEN}}"}}
      secret_fields: [pin]
""",
        encoding="utf-8",
    )
    output = tmp_path / "out.json"

    result = CliRunner().invoke(
        app, ["run", str(workload), "--duration", "0.3", "--rate", "20", "-o", str(output), "-v"]
    )

    assert result.exit_code == 0, result.output
    text = output.read_text(encoding="utf-8")
    assert json.loads(text)["summary"]["successful"] == 6
    for secret in ("from-env-secret", "literal-secret", "body-secret", "pin-secret"):
        assert secret not in text + result.output


def test_cli_reports_configuration_errors(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["run", str(tmp_path / "missing.yaml")])

    assert result.exit_code == 2
    assert "cannot read" in result.output


def test_cli_asks_before_loading_a_remote_target(tmp_path: Path) -> None:
    workload = tmp_path / "w.yaml"
    workload.write_text(
        "target: {base_url: 'http://example.invalid'}\n"
        "test: {rate_rps: 500}\n"
        "workload: {endpoints: [{path: /}]}\n"
    )

    result = CliRunner().invoke(app, ["run", str(workload)], input="n\n")

    assert result.exit_code == 1
    assert "authorised" in result.output


@pytest.mark.parametrize(
    ("url", "rate", "duration", "expected"),
    [
        ("http://localhost", 1000, 3600, False),
        ("http://127.0.0.2", 1000, 10, False),
        ("http://[::1]:80", 1000, 10, False),
        ("http://example.com", 100, 600, False),
        ("http://example.com", 101, 10, True),
        ("http://localhost.example.com", 101, 10, True),
        ("http://10.0.0.5", 1, 601, True),
    ],
)
def test_confirmation_rules(url: str, rate: float, duration: float, expected: bool) -> None:
    config = make_config(url, [{"path": "/"}], rate_rps=rate, duration_s=duration)

    assert needs_confirmation(config) is expected
