"""Benchmark the generator in three layers. Each sample runs in a fresh process.

Usage: python benchmarks/generator.py {null,loopback,delayed} [--repeats 3] [--duration 5]
"""

import argparse
import asyncio
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path
from types import TracebackType
from typing import Any, Self

import psutil

from trafficlab.config import parse_config
from trafficlab.engine.requests import build_requests
from trafficlab.engine.runner import TransportFactory, run_test
from trafficlab.reporting import build_report
from trafficlab.transport.aiohttp_transport import AiohttpTransport
from trafficlab.transport.base import Request, Response

PORT = 8799
DELAY_MS = 50
# (label, offered rate, concurrency, arrival process)
SCENARIOS: dict[str, list[tuple[str, int, int, str]]] = {
    "null": [(f"{r} rps", r, 100, "uniform") for r in (1_000, 5_000, 10_000, 20_000, 40_000)],
    "loopback": [
        *[(f"{r} rps {a}", r, 100, a) for r in (500, 2_000) for a in ("uniform", "poisson")],
        *[(f"{r} rps", r, 100, "uniform") for r in (5_000, 10_000)],
        *[(f"overload c={c}", 20_000, c, "uniform") for c in (10, 100, 500, 1_000)],
    ],
    "delayed": [(f"c={c}", 20_000, c, "uniform") for c in (10, 100, 500, 1_000)],
}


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


async def sample(args: argparse.Namespace) -> dict[str, Any]:
    config = parse_config(
        json.dumps(
            {
                "target": {"base_url": f"http://127.0.0.1:{PORT}"},
                "test": {
                    "duration_s": args.duration,
                    "warmup_s": 1,
                    "rate_rps": args.rate,
                    "concurrency": args.concurrency,
                },
                "workload": {"seed": 1, "arrivals": args.arrivals, "endpoints": [{"path": "/"}]},
                "safety": {"max_rate_rps": 1_000_000},
            }
        )
    )
    factory: TransportFactory = NullTransport if args.layer == "null" else AiohttpTransport
    process = psutil.Process()
    peak = 0

    async def watch_memory() -> None:
        nonlocal peak
        while True:
            peak = max(peak, process.memory_info().rss)
            await asyncio.sleep(0.1)

    watcher = asyncio.create_task(watch_memory())
    cpu, wall = time.process_time(), time.perf_counter()
    result = await run_test(
        config,
        build_requests(config, {}),
        stop=asyncio.Event(),
        force=asyncio.Event(),
        transport_factory=factory,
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


def drive(args: argparse.Namespace) -> None:
    server = None
    if args.layer != "null":
        delay = str(DELAY_MS if args.layer == "delayed" else 0)
        server = subprocess.Popen(
            [sys.executable, str(Path(__file__).with_name("server.py")), str(PORT), delay],
            stdout=subprocess.PIPE,
        )
        assert server.stdout is not None
        if server.stdout.readline().strip() != b"ready":
            raise SystemExit("benchmark server did not start")
    print(
        f"layer={args.layer} python={platform.python_version()} os={platform.platform()} "
        f"cpus={os.cpu_count()} duration={args.duration}s warmup=1s repeats={args.repeats}"
    )
    print(
        "| scenario | achieved rps (min-max) | dropped % | lag p50 / p99 ms | response p99 ms "
        "| CPU % | peak RSS MB | server CPU % |\n|---|---|---|---|---|---|---|---|"
    )
    try:
        for label, rate, concurrency, arrivals in SCENARIOS[args.layer]:
            if args.only not in label:
                continue
            samples, server_cpu = [], []
            for _ in range(args.repeats):
                watched = psutil.Process(server.pid) if server else None
                before = sum(watched.cpu_times()[:2]) if watched else 0.0
                started = time.perf_counter()
                command = [sys.executable, __file__, args.layer, "--duration", str(args.duration)]
                command += ["--rate", str(rate), "--concurrency", str(concurrency)]
                command += ["--arrivals", arrivals, "--sample"]
                samples.append(json.loads(subprocess.check_output(command, timeout=120)))
                if watched:
                    used = sum(watched.cpu_times()[:2]) - before
                    server_cpu.append(used / (time.perf_counter() - started) * 100)
            m = {k: statistics.median(s[k] for s in samples) for k in samples[0]}
            rps = [s["achieved_rps"] for s in samples]
            if m["failed"]:
                label += f" ({m['failed']:.0f} FAILED)"
            print(
                f"| {label} | {m['achieved_rps']:.0f} ({min(rps):.0f}-{max(rps):.0f}) "
                f"| {m['dropped_pct']:.1f} | {m['lag_p50_ms']:.2f} / {m['lag_p99_ms']:.2f} "
                f"| {m['resp_p99_ms']:.1f} | {m['cpu_pct']:.0f} | {m['rss_mb']:.0f} "
                f"| {f'{statistics.median(server_cpu):.0f}' if server_cpu else '-'} |",
                flush=True,
            )
    finally:
        if server:
            server.terminate()
            server.wait()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("layer", choices=sorted(SCENARIOS))
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--duration", type=float, default=5)
    parser.add_argument("--only", default="", help="Run scenarios whose name contains this.")
    parser.add_argument("--sample", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--rate", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--concurrency", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--arrivals", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.sample:
        print(json.dumps(asyncio.run(sample(args))))
    else:
        drive(args)


if __name__ == "__main__":
    main()
