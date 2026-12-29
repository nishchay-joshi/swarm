"""Live terminal view, redrawn once a second.

It draws plain text on purpose: a Rich table takes 2 to 15 ms to render, and any pause of the
event loop would show up as latency in the results.
"""

from collections import deque
from types import TracebackType
from typing import Self

from rich.console import Console
from rich.live import Live
from rich.text import Text

from trafficlab.config.models import Config
from trafficlab.metrics import Counts, TimelineRow

_HISTORY = 60
_BARS = "▁▂▃▄▅▆▇█"


def sparkline(values: list[float]) -> str:
    """Bars scaled from zero to the largest value."""
    top = max(values, default=0.0)
    if top <= 0:
        return _BARS[0] * len(values)
    return "".join(_BARS[round(value / top * (len(_BARS) - 1))] for value in values)


class Dashboard:
    def __init__(self, config: Config, console: Console) -> None:
        self._duration_s = config.test.duration_s
        self._concurrency = config.test.concurrency
        self._max_in_flight = config.test.effective_max_in_flight
        self._throughput: deque[float] = deque(maxlen=_HISTORY)
        warmup = config.test.warmup_s
        first = f"Warming up for {warmup:g}s ..." if warmup else "Starting ..."
        # transient: the final summary replaces the dashboard.
        self._live = Live(Text(first), console=console, auto_refresh=False, transient=True)

    def __enter__(self) -> Self:
        self._live.start(refresh=True)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._live.stop()

    def update(self, row: TimelineRow, totals: Counts) -> None:
        self._throughput.append(row.throughput_rps)
        self._live.update(Text(self.render(row, totals), no_wrap=True), refresh=True)

    def render(self, row: TimelineRow, totals: Counts) -> str:
        def ms(value: float | None) -> str:
            return "-" if value is None else f"{value:.1f}"

        state = "finishing requests in flight" if row.elapsed_s > self._duration_s else "running"
        error_rate = totals.failed / totals.completed if totals.completed else 0.0
        return "\n".join(
            [
                f"{min(row.elapsed_s, self._duration_s):.0f} of {self._duration_s:g}s  {state}"
                "  (Ctrl+C to stop)",
                f"Throughput   {row.throughput_rps:.1f}/s  {sparkline(list(self._throughput))}",
                f"Latency ms   p50 {ms(row.p50_ms)}  p95 {ms(row.p95_ms)}  p99 {ms(row.p99_ms)}"
                "  (last second)",
                f"Requests     ok {totals.successful}  failed {totals.failed} ({error_rate:.2%})"
                f"  injected {totals.injected}  dropped {totals.dropped}",
                f"Load         on the wire {row.in_flight} of {self._concurrency}"
                f"  queued {row.queued}  limit {self._max_in_flight}",
            ]
        )
