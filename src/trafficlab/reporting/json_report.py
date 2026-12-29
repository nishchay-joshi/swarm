"""The JSON report: results plus everything needed to repeat the run (secrets removed)."""

import json
import os
import platform
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from typing import Any

from trafficlab import __version__
from trafficlab.config.models import Config, OverloadPolicy
from trafficlab.config.secrets import redact
from trafficlab.engine.runner import RunResult
from trafficlab.metrics import Counts

SCHEMA_VERSION = 1
_LAG_WARNING_MS = 10.0
_SATURATION_WARNING = 0.01


def redacted_config(config: Config) -> dict[str, Any]:
    data = config.model_dump(mode="json")
    data["target"]["headers"] = redact(data["target"]["headers"])
    for raw, endpoint in zip(data["workload"]["endpoints"], config.workload.endpoints, strict=True):
        for name in ("headers", "query", "body"):
            raw[name] = redact(raw[name], endpoint.secret_fields)
        raw["secret_fields"] = sorted(endpoint.secret_fields)
        if endpoint.expected_status is not None:
            raw["expected_status"] = sorted(endpoint.expected_status)
    return data


def _counts(counts: Counts) -> dict[str, Any]:
    completed = counts.completed
    return {
        **asdict(counts),
        "failed": counts.failed,
        "completed": completed,
        "error_rate": counts.failed / completed if completed else 0.0,
        "timeout_rate": counts.timeouts / completed if completed else 0.0,
    }


def _warnings(config: Config, result: RunResult) -> list[str]:
    recorder, warnings = result.recorder, []
    saturated = result.load.summary()["saturated_fraction"]
    lag = recorder.scheduler_lag.percentile_ms(99)
    if lag is not None and lag > _LAG_WARNING_MS:
        blocked = config.queue.overload is OverloadPolicy.BLOCK and saturated > _SATURATION_WARNING
        cause = "the full queue held requests back" if blocked else "the generator may be too slow"
        warnings.append(f"Scheduler lag p99 was {lag:.1f} ms: {cause}.")
    if result.unreleased:
        warnings.append(
            f"{result.unreleased} requests were never released: scheduling was still behind "
            "when the test ended."
        )
    if recorder.totals.injected or recorder.injected_delay.count:
        warnings.append(
            "Failure injection was on. Injected faults are not backend failures, but slow ones "
            "occupy workers and can make other requests wait."
        )
    if recorder.totals.dropped:
        warnings.append(f"{recorder.totals.dropped} requests were dropped because of overload.")
    if saturated > _SATURATION_WARNING:
        warnings.append(f"The queue was full for {saturated:.0%} of the test.")
    if recorder.totals.cancelled:
        warnings.append(f"{recorder.totals.cancelled} requests were cancelled at shutdown.")
    if not recorder.latency.count:
        warnings.append("No latency samples were recorded.")
    elif low := recorder.latency.summary()["low_sample_percentiles"]:
        warnings.append(f"Too few samples to trust {', '.join(low)}.")
    return warnings


def build_report(config: Config, result: RunResult) -> dict[str, Any]:
    recorder = result.recorder
    totals = recorder.totals
    busy_s = max(result.window_s, recorder.last_finished - recorder.measure_from)
    return {
        "schema_version": SCHEMA_VERSION,
        "environment": {
            "trafficlab": __version__,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "libraries": {n: version(n) for n in ("aiohttp", "hdrhistogram", "pydantic")},
        },
        "started_at": result.started_at.isoformat(),
        "seed": result.seed,
        "interrupted": result.interrupted,
        "config": redacted_config(config),
        "summary": {
            **_counts(totals),
            "unreleased": result.unreleased,
            "window_s": result.window_s,
            "offered_rps": totals.offered / result.window_s if result.window_s else 0.0,
            "throughput_rps": totals.completed / busy_s if busy_s else 0.0,
            "received_bytes_per_s": totals.bytes_received / busy_s if busy_s else 0.0,
        },
        "latency": {
            "response": recorder.latency.summary(),
            "service_time": recorder.service_time.summary(),
            "queue_wait": recorder.queue_wait.summary(),
            "scheduler_lag": recorder.scheduler_lag.summary(),
            "server_reported": recorder.server_timing.summary(),
        },
        "injection": {
            "faults": dict(sorted(recorder.injected_kinds.items())),
            "delay": recorder.injected_delay.summary(),
            "experienced_latency": recorder.experienced.summary(),
        },
        "load": result.load.summary(),
        "latency_histogram": recorder.latency.buckets(),
        "status_codes": {str(k): v for k, v in sorted(recorder.status_codes.items())},
        "error_kinds": dict(sorted(recorder.error_kinds.items())),
        "endpoints": [
            {
                "method": endpoint.method.value,
                "path": endpoint.path,
                **_counts(counts),
                "latency": latency.summary(),
            }
            for endpoint, counts, latency in zip(
                config.workload.endpoints,
                recorder.per_endpoint,
                recorder.endpoint_latency,
                strict=True,
            )
        ],
        "timeline": [asdict(row) for row in recorder.timeline],
        "warnings": _warnings(config, result),
    }


def write_report(report: dict[str, Any], path: Path) -> None:
    """Write to a temporary file first so a crash cannot leave a truncated report."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)
