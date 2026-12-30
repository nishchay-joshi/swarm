import asyncio
import csv
import json
import re
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from typer.testing import CliRunner

from swarm.cli import app
from swarm.config import parse_config
from swarm.engine.requests import build_requests
from swarm.engine.runner import run_test
from swarm.errors import ReportError
from swarm.metrics import LatencyHistogram
from swarm.reporting import build_report, load_report, render_html, write_report
from swarm.reporting.charts import Series, line_chart, nice_ticks
from swarm.transport.base import Request, Response, TransportError


class FlakyBackend:
    """No network; every tenth request fails and paths ending in 500 return that status."""

    def __init__(self, max_connections: int) -> None:
        self.sent = 0

    async def __aenter__(self) -> "FlakyBackend":
        return self

    async def __aexit__(self, *error: object) -> None:
        pass

    async def send(self, request: Request) -> Response:
        self.sent += 1
        await asyncio.sleep(0.002)
        if self.sent % 10 == 0:
            raise TransportError("connect")
        return Response(500 if request.url.endswith("500") else 200, 2, 1.0)


@pytest.fixture(scope="module")
def saved(tmp_path_factory: pytest.TempPathFactory) -> Path:
    config = parse_config(
        """
target: {base_url: "http://localhost"}
test: {duration_s: 2.2, rate_rps: 200}
failure_injection: {http_error_probability: 0.1}
workload:
  seed: 1
  endpoints:
    - {path: /ok, weight: 9, name: Home & <b>feed</b>}
    - {path: "/<script>alert(1)</script>/500"}
"""
    )
    result = asyncio.run(
        run_test(
            config,
            build_requests(config, {}),
            stop=asyncio.Event(),
            force=asyncio.Event(),
            transport_factory=FlakyBackend,
        )
    )
    path = tmp_path_factory.mktemp("report") / "results.json"
    write_report(build_report(config, result), path)
    return path


def test_csv_holds_the_same_timeline_as_the_json(saved: Path, tmp_path: Path) -> None:
    output = tmp_path / "timeline.csv"

    result = CliRunner().invoke(app, ["report", str(saved), "--csv", str(output)])

    assert result.exit_code == 0, result.output
    assert "Offered 440" in result.output
    with output.open(encoding="utf-8", newline="") as file:
        rows = [
            {key: float(value) if value else None for key, value in row.items()}
            for row in csv.DictReader(file)
        ]
    assert rows == load_report(saved)["timeline"]


def test_html_report_is_self_contained_escaped_and_complete(saved: Path, tmp_path: Path) -> None:
    output = tmp_path / "report.html"

    result = CliRunner().invoke(app, ["report", str(saved), "--html", str(output)])

    assert result.exit_code == 0, result.output
    html = output.read_text(encoding="utf-8")
    assert "<script>alert(1)" not in html
    assert "&lt;script&gt;alert(1)" in html
    assert not re.search(r"""(src|href)=|url\(|@import""", html)
    for heading in (
        "Throughput",
        "Latency",
        "Error rate",
        "Concurrency and queue",
        "Latency distribution",
        "Outcomes",
        "Latency breakdown",
        "Endpoints",
        "Configuration",
    ):
        assert f">{heading}<" in html
    assert html.count("<svg") == 5
    assert "HTTP 500" in html
    assert "connect" in html


def test_endpoints_with_the_same_path_can_be_told_apart(saved: Path) -> None:
    report = load_report(saved)
    named, unnamed = report["endpoints"]

    assert named["name"] == "Home & <b>feed</b>"
    assert unnamed["name"] == f"GET {unnamed['path']}"
    assert "Home &amp; &lt;b&gt;feed&lt;/b&gt;" in render_html(report)


def test_reports_from_before_names_still_render(saved: Path) -> None:
    report = load_report(saved)
    for endpoint in report["endpoints"]:
        del endpoint["name"]

    assert "GET /ok" in render_html(report)


def test_html_report_copes_with_a_run_without_samples(saved: Path) -> None:
    report = load_report(saved)
    empty = LatencyHistogram().summary()
    report["timeline"] = report["latency_histogram"] = []
    report["latency"] = dict.fromkeys(report["latency"], empty)

    assert "No data." in render_html(report)


def test_gaps_in_a_line_are_not_drawn_as_zero() -> None:
    chart = line_chart("t", [1, 2, 3, 4], [Series("a", [1, None, 3, 4])])
    path = chart.split('class="line s1" d="')[1].split('"')[0]

    # Three points; the pen lifts (M) over the missing one instead of drawing (L) through it.
    assert re.findall(r"[ML]", path) == ["M", "M", "L"]


def test_axis_labels_fit_in_the_margin() -> None:
    """Regression: the first digit of "1,500 ms" was cut off."""
    chart = line_chart("t", [1, 2], [Series("a", [10, 14_000])], " ms")
    labels = re.findall(r'x="([\d.]+)" y="[\d.]+" text-anchor="end">([^<]+)<', chart)

    assert "15,000 ms" in [text for _, text in labels]
    for right_edge, text in labels:
        assert len(text) * 6.6 <= float(right_edge)  # average character width at 12 px


@given(st.floats(1e-6, 1e9))
def test_axis_ticks_cover_the_data_with_few_round_steps(top: float) -> None:
    ticks = nice_ticks(top)

    assert ticks[0] == 0
    assert ticks[-1] >= top * (1 - 1e-6)
    assert 2 <= len(ticks) <= 6


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("not json", "not valid JSON"),
        ("[]", "not a Swarm report"),
        ('{"schema_version": 99}', "version 99"),
        ('{"schema_version": 1}', "damaged"),
    ],
)
def test_unusable_files_are_explained(tmp_path: Path, text: str, message: str) -> None:
    path = tmp_path / "bad.json"
    path.write_text(text)

    with pytest.raises(ReportError, match=message):
        load_report(path)


def test_damage_inside_a_section_is_an_error_not_a_crash(saved: Path, tmp_path: Path) -> None:
    data: dict[str, Any] = json.loads(saved.read_text(encoding="utf-8"))
    del data["summary"]["offered"]
    path = tmp_path / "damaged.json"
    path.write_text(json.dumps(data))

    result = CliRunner().invoke(app, ["report", str(path)])

    assert result.exit_code == 2
    assert "damaged" in result.output
