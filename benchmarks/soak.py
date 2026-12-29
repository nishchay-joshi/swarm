"""Run a long mixed workload and check that nothing accumulates.

Run: python benchmarks/soak.py [MINUTES]. Exits with 1 if memory or tasks grew.
"""

import asyncio
import json
import statistics
import subprocess
import sys

import psutil

from trafficlab.config import parse_config
from trafficlab.engine.requests import build_requests
from trafficlab.engine.runner import run_test
from trafficlab.metrics import Counts, TimelineRow
from trafficlab.reporting import build_report

SETTLE_S = 60
MAX_GROWTH_MB = 10.0


async def soak(minutes: float, port: int) -> bool:
    config = parse_config(
        json.dumps(
            {
                "target": {"base_url": f"http://127.0.0.1:{port}"},
                "test": {"duration_s": minutes * 60, "rate_rps": 300, "concurrency": 100},
                "workload": {
                    "seed": 1,
                    "arrivals": "poisson",
                    "profile": {"type": "bursty", "high_rps": 1_000, "high_s": 5, "low_s": 5},
                    "endpoints": [{"path": "/a", "weight": 3}, {"path": "/b", "timeout_s": 1}],
                },
                "rate_limiter": {"algorithm": "token_bucket", "capacity": 100, "refill_rps": 900},
                "failure_injection": {
                    "http_error_probability": 0.01,
                    "timeout_probability": 0.001,
                    "latency": {"probability": 0.02, "delay_ms": 20, "distribution": "pareto"},
                },
            }
        )
    )
    process = psutil.Process()
    memory_mb: list[float] = []
    tasks: list[int] = []
    connections: list[int] = []

    def observe(row: TimelineRow, totals: Counts) -> None:
        memory_mb.append(process.memory_info().rss / 1e6)
        tasks.append(len(asyncio.all_tasks()))
        connections.append(len(process.net_connections()))
        if len(memory_mb) % 60 == 0:
            print(
                f"{len(memory_mb) // 60:3} min  {memory_mb[-1]:.1f} MB  {tasks[-1]} tasks  "
                f"{connections[-1]} connections  {totals.offered:,} requests",
                flush=True,
            )

    result = await run_test(
        config,
        build_requests(config, {}),
        stop=asyncio.Event(),
        force=asyncio.Event(),
        on_tick=observe,
    )
    summary = build_report(config, result)["summary"]
    window = min(SETTLE_S, len(memory_mb) // 3)
    before = statistics.median(memory_mb[window : 2 * window])
    growth_mb = statistics.median(memory_mb[-window:]) - before
    # aiohttp uses a short-lived task per connection it opens, so allow one for each.
    task_growth = statistics.median(tasks[-window:]) - statistics.median(tasks[window : 2 * window])
    task_limit = 2 * config.test.concurrency + 10
    left_over = len(asyncio.all_tasks()) - 1
    print(
        f"\n{summary['offered']:,} requests, {summary['failed']} failed, "
        f"{summary['injected']:,} injected, {summary['dropped']} dropped\n"
        f"memory growth after the first {window} s: {growth_mb:+.1f} MB (limit {MAX_GROWTH_MB:g})\n"
        f"task growth: {task_growth:+g}, most tasks: {max(tasks)} (limit {task_limit}), "
        f"left over: {left_over}\nmost connections: {max(connections)}"
    )
    accounted = summary["completed"] + summary["injected"] + summary["dropped"]
    return (
        growth_mb < MAX_GROWTH_MB
        and task_growth <= 0  # fewer is fine: workers leave during the final drain
        and max(tasks) <= task_limit
        and left_over == 0
        and max(connections) <= config.test.concurrency
        and summary["offered"] == accounted + summary["cancelled"]
    )


def main() -> None:
    minutes = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
    command = [sys.executable, "-m", "trafficlab.benchmark.server", "0", "5"]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as server:
        assert server.stdout is not None
        _, pid, port = server.stdout.readline().decode().split()
        try:
            passed = asyncio.run(soak(minutes, int(port)))
        finally:
            psutil.Process(int(pid)).terminate()
    print("PASSED" if passed else "FAILED")
    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
