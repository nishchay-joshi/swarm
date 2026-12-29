import io
import time

from rich.console import Console

from trafficlab.config import parse_config
from trafficlab.metrics import Counts, TimelineRow
from trafficlab.reporting.dashboard import Dashboard, sparkline

CONFIG = parse_config(
    "{target: {base_url: 'http://localhost'}, workload: {endpoints: [{path: /}]},"
    " test: {duration_s: 60, warmup_s: 5, concurrency: 10}}"
)
ROW = TimelineRow(12.0, 100, 5, 0, 3, 99.5, 1.0, 2.0, None, 7, 4)
TOTALS = Counts(offered=1203, successful=1140, unexpected_status=60, dropped=3)


def test_shows_the_current_state() -> None:
    output = io.StringIO()
    console = Console(file=output, force_terminal=True, width=100)
    with Dashboard(CONFIG, console) as dashboard:
        dashboard.update(ROW, TOTALS)
    text = output.getvalue()

    for part in (
        "Warming up for 5s",
        "12 of 60s  running",
        "99.5/s",
        "p50 1.0  p95 2.0  p99 -",
        "failed 60 (5.00%)",
        "dropped 3",
        "on the wire 7 of 10",
    ):
        assert part in text


def test_sparkline_scales_from_zero() -> None:
    assert sparkline([0, 50, 100]) == "▁▅█"
    assert sparkline([0, 0]) == "▁▁"
    assert sparkline([]) == ""


def test_a_redraw_is_too_short_to_disturb_the_measurement() -> None:
    console = Console(file=io.StringIO(), force_terminal=True, width=100)
    timings = []
    with Dashboard(CONFIG, console) as dashboard:
        for _ in range(60):
            before = time.perf_counter()
            dashboard.update(ROW, TOTALS)
            timings.append(time.perf_counter() - before)

    assert sorted(timings)[30] < 0.003
