"""Drive the benchmark: start the server, run every sample, summarise as Markdown."""

import json
import os
import platform
import statistics
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.metadata import version
from typing import Any

import psutil

from trafficlab.benchmark.scenarios import DELAY_MS, NO_NETWORK, SCENARIOS
from trafficlab.errors import TrafficLabError

_OVERHEAD_S = 2.0  # warmup and process start, per sample
_HEADER = (
    "| scenario | achieved rps (min-max) | dropped % | lag p50 / p99 ms | response p99 ms "
    "| CPU % | peak RSS MB | server CPU % |\n|---|---|---|---|---|---|---|---|"
)


@contextmanager
def _server(layer: str) -> Iterator[tuple[int, psutil.Process | None]]:
    """Yield the port and process of a local server, or (0, None) if none is needed."""
    if layer in NO_NETWORK:
        yield 0, None
        return
    delay = str(DELAY_MS if layer == "delayed" else 0)
    command = [sys.executable, "-m", "trafficlab.benchmark.server", "0", delay]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as launched:
        assert launched.stdout is not None
        words = launched.stdout.readline().decode().split()
        if len(words) != 3 or words[0] != "ready":
            launched.kill()
            raise TrafficLabError("the benchmark server did not start")
        process = psutil.Process(int(words[1]))
        try:
            yield int(words[2]), process
        finally:
            process.terminate()


def _cpu_s(process: psutil.Process) -> float:
    times = process.cpu_times()
    return float(times.user + times.system)


def _sample(layer: str, index: int, duration_s: float, port: int) -> dict[str, Any]:
    command = [sys.executable, "-m", "trafficlab.benchmark.sample"]
    command += [layer, str(index), str(duration_s), str(port)]
    try:
        output = subprocess.check_output(command, timeout=60 + 10 * duration_s)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        raise TrafficLabError(f"a benchmark sample failed: {type(error).__name__}") from error
    figures: dict[str, Any] = json.loads(output)
    return figures


def _row(label: str, samples: list[dict[str, Any]], server_cpu: list[float]) -> str:
    m = {key: statistics.median(s[key] for s in samples) for key in samples[0]}
    rps = [s["achieved_rps"] for s in samples]
    if m["failed"]:
        label += f" ({m['failed']:.0f} FAILED)"
    server = f"{statistics.median(server_cpu):.0f}" if server_cpu else "-"
    return (
        f"| {label} | {m['achieved_rps']:.0f} ({min(rps):.0f}-{max(rps):.0f}) "
        f"| {m['dropped_pct']:.1f} | {m['lag_p50_ms']:.2f} / {m['lag_p99_ms']:.2f} "
        f"| {m['resp_p99_ms']:.1f} | {m['cpu_pct']:.0f} | {m['rss_mb']:.0f} | {server} |"
    )


def estimated_s(layers: list[str], duration_s: float, repeats: int, only: str) -> float:
    count = sum(only in scenario.label for layer in layers for scenario in SCENARIOS[layer])
    return count * repeats * (duration_s + _OVERHEAD_S)


def run_layers(layers: list[str], duration_s: float, repeats: int, only: str) -> Iterator[str]:
    """Yield Markdown lines as results come in."""
    libraries = ", ".join(f"{name} {version(name)}" for name in ("aiohttp", "pydantic"))
    yield (
        f"Python {platform.python_version()}, {libraries}, {platform.platform()}, "
        f"{os.cpu_count()} logical CPUs. {duration_s:g} s per sample after 1 s of warmup, "
        f"median of {repeats}."
    )
    for layer in layers:
        yield f"\n### {layer}\n\n{_HEADER}"
        with _server(layer) as (port, server):
            for index, scenario in enumerate(SCENARIOS[layer]):
                if only not in scenario.label:
                    continue
                samples, server_cpu = [], []
                for _ in range(repeats):
                    cpu_before = _cpu_s(server) if server else 0.0
                    started = time.perf_counter()
                    samples.append(_sample(layer, index, duration_s, port))
                    if server:
                        used = _cpu_s(server) - cpu_before
                        server_cpu.append(100 * used / (time.perf_counter() - started))
                yield _row(scenario.label, samples, server_cpu)
