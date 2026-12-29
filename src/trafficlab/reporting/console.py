"""Short terminal summary of a report."""

from typing import Any

from rich.console import Console
from rich.table import Table


def print_summary(report: dict[str, Any], console: Console) -> None:
    s = report["summary"]
    console.print(
        f"Offered {s['offered']} ({s['offered_rps']:.1f}/s)  completed {s['completed']} "
        f"({s['throughput_rps']:.1f}/s)  ok {s['successful']}  failed {s['failed']} "
        f"({s['error_rate']:.2%})  timeouts {s['timeouts']}  injected {s['injected']}  "
        f"dropped {s['dropped']}  "
        f"cancelled {s['cancelled']}"
    )
    table = Table("latency (ms)", "p50", "p90", "p95", "p99", "p99.9", "max")
    for label, key in (
        ("response (from intended send)", "response"),
        ("service time", "service_time"),
        ("queue wait", "queue_wait"),
        ("scheduler lag", "scheduler_lag"),
        ("server reported", "server_reported"),
    ):
        data = report["latency"][key]
        if data["count"]:
            names = ("p50", "p90", "p95", "p99", "p99.9")
            values = [data[f"{n}_ms"] for n in names] + [data["max_ms"]]
            table.add_row(label, *(f"{v:.2f}" for v in values))
    console.print(table)
    load = report["load"]
    console.print(
        f"In flight mean {load['in_flight_mean']:.1f}, peak {load['in_flight_peak']}  "
        f"queue mean {load['queue_mean']:.1f}, peak {load['queue_peak']}, "
        f"both together peak {load['admitted_peak']} of {load['max_in_flight']}, "
        f"full {load['saturated_fraction']:.1%} of the time"
    )
    if report["status_codes"]:
        console.print("Status codes:", report["status_codes"])
    if report["error_kinds"]:
        console.print("Transport errors:", report["error_kinds"])
    injection = report["injection"]
    if injection["faults"]:
        console.print("Injected faults:", injection["faults"])
    if injection["delay"]["count"]:
        experienced = injection["experienced_latency"]
        console.print(
            f"Injected delay on {injection['delay']['count']} requests; latency including it: "
            f"p50 {experienced['p50_ms']:.2f}, p99 {experienced['p99_ms']:.2f} ms"
        )
    for warning in report["warnings"]:
        console.print(f"Warning: {warning}", style="yellow", markup=False)
