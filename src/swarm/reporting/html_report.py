"""A single HTML file with every chart. It loads nothing from the network."""

import json
from collections.abc import Iterable, Sequence
from datetime import datetime
from html import escape
from typing import Any

from swarm.metrics.histogram import BUCKET_BOUNDS_MS
from swarm.reporting.charts import Series, column_chart, line_chart, number
from swarm.reporting.html_assets import CSS, SCRIPT

_MIN_INTERVAL_S = 0.5
_PERCENTILES = ("p50", "p90", "p95", "p99", "p99.9")


def _ms(value: float | None) -> str:
    return "-" if value is None else number(value)


def _table(header: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    head = "".join(f"<th>{escape(cell)}</th>" for cell in header)
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _card(title: str, note: str, content: str, *, wide: bool = False) -> str:
    kind = "card wide" if wide else "card"
    return (
        f'<section class="{kind}"><h2>{escape(title)}</h2>'
        f'<p class="sub">{escape(note)}</p>{content}</section>'
    )


def _lines(
    title: str, note: str, x: Sequence[float], series: Sequence[Series], suffix: str = ""
) -> str:
    legend = ""
    if len(series) > 1:
        keys = "".join(
            f'<span><i class="key k{index}"></i>{escape(item.name)}</span>'
            for index, item in enumerate(series, start=1)
        )
        legend = f'<div class="legend">{keys}</div>'
    return _card(title, note, legend + line_chart(title, x, series, suffix))


def _full_intervals(timeline: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Leave out the last sliver of a second, whose rate would be a meaningless spike."""
    rows, previous = [], 0.0
    for row in timeline:
        if row["elapsed_s"] - previous >= _MIN_INTERVAL_S:
            rows.append(row)
        previous = row["elapsed_s"]
    return rows or timeline


def _histogram_columns(buckets: list[dict[str, Any]]) -> list[tuple[str, int]]:
    """Fill the empty bands between the first and last used one, so gaps stay visible."""
    bounds: list[float | None] = [*BUCKET_BOUNDS_MS, None]
    counts = {bucket["le_ms"]: bucket["count"] for bucket in buckets}
    used = [index for index, bound in enumerate(bounds) if bound in counts]
    if not used:
        return []
    columns = []
    for bound in bounds[used[0] : used[-1] + 1]:
        label = f"≤{bound:g} ms" if bound is not None else f">{BUCKET_BOUNDS_MS[-1]:g} ms"
        columns.append((label, counts.get(bound, 0)))
    return columns


def _outcome_rows(report: dict[str, Any]) -> list[tuple[str, str, str, str]]:
    offered = report["summary"]["offered"] or 1
    groups = [
        ("Response from the backend", {f"HTTP {k}": v for k, v in report["status_codes"].items()}),
        ("No response", report["error_kinds"]),
        ("Injected by Swarm", report["injection"]["faults"]),
        (
            "Not sent or not finished",
            {name: report["summary"][name] for name in ("dropped", "cancelled")},
        ),
    ]
    return [
        (str(name), group, f"{count:,}", f"{count / offered:.2%}")
        for group, counts in groups
        for name, count in counts.items()
        if count
    ]


def _latency_row(name: str, data: dict[str, Any]) -> list[str]:
    values = [data["mean_ms"], *(data[f"{p}_ms"] for p in _PERCENTILES), data["max_ms"]]
    return [name, f"{data['count']:,}", *map(_ms, values)]


def _charts(report: dict[str, Any]) -> str:
    rows = _full_intervals(report["timeline"])
    x = [row["elapsed_s"] for row in rows]

    def column(name: str) -> list[float | None]:
        return [row[name] for row in rows]

    error_rate = [
        100 * row["failed"] / row["completed"] if row["completed"] else None for row in rows
    ]
    latency = [Series(name, column(f"{name}_ms")) for name in ("p50", "p95", "p99")]
    load = [Series("On the wire", column("in_flight")), Series("Queued", column("queued"))]
    cards = [
        _lines("Throughput", "Requests completed per second", x,
               [Series("completed", column("throughput_rps"))], "/s"),
        _lines("Latency", "Per second, from the intended send time", x, latency, " ms"),
        _lines("Error rate", "Backend failures as a share of completed requests", x,
               [Series("failed", error_rate)], "%"),
        _lines("Concurrency and queue", "Requests, sampled once a second", x, load),
        _card(
            "Latency distribution",
            "Requests per latency band, in ms. Bands widen to the right",
            column_chart("Latency distribution", _histogram_columns(report["latency_histogram"])),
        ),
        _card(
            "Outcomes",
            "What happened to every offered request",
            _table(("Outcome", "Source", "Requests", "Share"), _outcome_rows(report)),
        ),
    ]  # fmt: skip
    return f'<div class="charts">{"".join(cards)}</div>'


def _tables(report: dict[str, Any]) -> str:
    latency = report["latency"]
    header = ("", "Samples", "Mean", *_PERCENTILES, "Max")
    kinds = [
        ("Response, from the intended send time", latency["response"]),
        ("Service time, from the actual send", latency["service_time"]),
        ("Waiting in the queue", latency["queue_wait"]),
        ("Scheduler lag", latency["scheduler_lag"]),
        ("Reported by the server", latency["server_reported"]),
    ]
    if report["summary"]["injected"] or report["injection"]["delay"]["count"]:
        kinds.append(
            ("Experienced, with injected delays", report["injection"]["experienced_latency"])
        )
    endpoints = [
        [
            e.get("name") or f"{e['method']} {e['path']}",  # older reports have no name
            f"{e['offered']:,}",
            f"{e['failed']:,}",
            f"{e['error_rate']:.2%}",
            *(_ms(e["latency"][f"{p}_ms"]) for p in ("p50", "p95", "p99")),
        ]
        for e in report["endpoints"]
    ]
    return _card(
        "Latency breakdown",
        "Milliseconds",
        _table(header, [_latency_row(name, data) for name, data in kinds if data["count"]]),
        wide=True,
    ) + _card(
        "Endpoints",
        "Latency in milliseconds",
        _table(("Endpoint", "Offered", "Failed", "Error rate", "p50", "p95", "p99"), endpoints),
        wide=True,
    )


def _appendix(report: dict[str, Any]) -> str:
    timeline = report["timeline"]
    names = list(timeline[0]) if timeline else []
    rows = [[_ms(row[name]) for name in names] for row in timeline]
    bands = _histogram_columns(report["latency_histogram"])
    details = [
        ("Timeline as a table", _table(names, rows)),
        (
            "Latency distribution as a table",
            _table(("Band", "Requests"), [(label, f"{count:,}") for label, count in bands]),
        ),
        ("Configuration", _json({"seed": report["seed"], **report["config"]})),
        ("Environment", _json(report["environment"])),
    ]
    return "".join(
        f"<details><summary>{escape(title)}</summary>{content}</details>"
        for title, content in details
    )


def _json(value: Any) -> str:
    return f"<pre>{escape(json.dumps(value, indent=2))}</pre>"


def render_html(report: dict[str, Any]) -> str:
    summary = report["summary"]
    target = report["config"]["target"]["base_url"]
    tiles = [
        ("Offered", f"{number(summary['offered_rps'])}/s"),
        ("Throughput", f"{number(summary['throughput_rps'])}/s"),
        ("Error rate", f"{summary['error_rate']:.2%}"),
        ("p50 latency", f"{_ms(report['latency']['response']['p50_ms'])} ms"),
        ("p99 latency", f"{_ms(report['latency']['response']['p99_ms'])} ms"),
        ("Dropped", f"{summary['dropped']:,}"),
    ]
    tile_html = "".join(f"<div><span>{escape(n)}</span><b>{escape(v)}</b></div>" for n, v in tiles)
    warnings = "".join(f"<li>{escape(str(text))}</li>" for text in report["warnings"])
    started = f"{datetime.fromisoformat(report['started_at']):%d %B %Y, %H:%M} UTC"
    state = " · interrupted" if report["interrupted"] else ""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy"
 content="default-src 'none';style-src 'unsafe-inline';script-src 'unsafe-inline'">
<title>Swarm report: {escape(target)}</title><style>{CSS}</style></head>
<body><main><h1>{escape(target)}</h1>
<p class="sub">{escape(started)} · {summary["window_s"]:.0f} s measured{state}</p>
<div class="tiles">{tile_html}</div>
{f'<ul class="warnings">{warnings}</ul>' if warnings else ""}
<div style="height:16px"></div>
{_charts(report)}{_tables(report)}{_appendix(report)}
</main><div id="tip" hidden></div><script>{SCRIPT}</script></body></html>
"""
