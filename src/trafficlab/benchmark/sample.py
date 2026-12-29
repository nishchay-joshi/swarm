"""Run one scenario in this process and print its figures as JSON.

Started by the harness, so that every sample gets a fresh process:
``python -m trafficlab.benchmark.sample LAYER INDEX DURATION PORT``.
"""

import asyncio
import io
import json
import sys
import time
from types import TracebackType
from typing import Any, Self

import psutil
from rich.console import Console

from trafficlab.benchmark.scenarios import NO_NETWORK, SCENARIOS
from trafficlab.config import parse_config
from trafficlab.engine.requests import build_requests
from trafficlab.engine.runner import TransportFactory, run_test
from trafficlab.reporting import build_report
from trafficlab.reporting.dashboard import Dashboard
from trafficlab.transport.aiohttp_transport import AiohttpTransport
from trafficlab.transport.base import Request, Response


class NullTransport:
    """Answers immediately after one trip through the event loop."""

    def __init__(self, max_connections: int) -> None:
        pass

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
        await asyncio.sleep(0)
        return Response(200, 2)


async def sample(layer: str, index: int, duration_s: float, port: int) -> dict[str, Any]:
    scenario = SCENARIOS[layer][index]
    config = parse_config(
        json.dumps(
            {
                "target": {"base_url": f"http://127.0.0.1:{port}"},
                "test": {
                    "duration_s": duration_s,
                    "warmup_s": 1,
                    "rate_rps": scenario.rate,
                    "concurrency": scenario.concurrency,
                },
                "workload": {"seed": 1, "endpoints": [{"path": "/"}], **scenario.workload},
                "safety": {"max_rate_rps": 1_000_000},
                **scenario.extra,
            }
        )
    )
    factory: TransportFactory = NullTransport if layer in NO_NETWORK else AiohttpTransport
    process = psutil.Process()
    peak = 0

    async def watch_memory() -> None:
        nonlocal peak
        while True:
            peak = max(peak, process.memory_info().rss)
            await asyncio.sleep(0.1)

    watcher = asyncio.create_task(watch_memory())
    cpu, wall = time.process_time(), time.perf_counter()
    # Drawn as for a real terminal, but written to memory: standard output carries the result.
    screen = Console(file=io.StringIO(), force_terminal=True, width=100)
    with Dashboard(config, screen) as dashboard:
        result = await run_test(
            config,
            build_requests(config, {}),
            stop=asyncio.Event(),
            force=asyncio.Event(),
            transport_factory=factory,
            on_tick=dashboard.update if scenario.dashboard else None,
        )
    cpu_percent = (time.process_time() - cpu) / (time.perf_counter() - wall) * 100
    watcher.cancel()
    report = build_report(config, result)
    summary, latency = report["summary"], report["latency"]
    return {
        "achieved_rps": summary["throughput_rps"],
        "dropped_pct": 100 * summary["dropped"] / max(1, summary["offered"]),
        "failed": summary["failed"],
        "lag_p50_ms": latency["scheduler_lag"]["p50_ms"],
        "lag_p99_ms": latency["scheduler_lag"]["p99_ms"],
        "resp_p99_ms": latency["response"]["p99_ms"],
        "cpu_pct": cpu_percent,
        "rss_mb": peak / 1e6,
    }


if __name__ == "__main__":
    _, layer_arg, index_arg, duration_arg, port_arg = sys.argv
    figures = asyncio.run(sample(layer_arg, int(index_arg), float(duration_arg), int(port_arg)))
    print(json.dumps(figures))
