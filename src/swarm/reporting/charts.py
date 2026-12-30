"""Inline SVG charts. Text is escaped here; callers pass plain strings."""

import json
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from html import escape

_WIDTH, _HEIGHT = 640, 240
_LEFT, _RIGHT, _TOP, _BOTTOM = 72, 12, 12, 34
_PLOT_W = _WIDTH - _LEFT - _RIGHT
_PLOT_H = _HEIGHT - _TOP - _BOTTOM
_MAX_BAR = 24.0


@dataclass(frozen=True, slots=True)
class Series:
    name: str
    values: Sequence[float | None]


def nice_ticks(top: float, count: int = 4) -> list[float]:
    """Round tick values from 0 to at least ``top``."""
    if top <= 0:
        return [0.0, 1.0]
    raw = top / count
    magnitude = 10.0 ** math.floor(math.log10(raw))
    step = next(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= raw * (1 - 1e-9))
    return [i * step for i in range(math.ceil(top / step - 1e-9) + 1)]


def number(value: float) -> str:
    if value >= 100 or value == int(value):
        return f"{value:,.0f}"
    return f"{value:,.2f}".rstrip("0").rstrip(".") if value >= 0.01 else f"{value:.2g}"


def _frame(title: str, body: str, data: str = "") -> str:
    return (
        f'<svg viewBox="0 0 {_WIDTH} {_HEIGHT}" role="img" aria-label="{escape(title)}"{data}>'
        f"{body}</svg>"
    )


def _y_axis(ticks: Sequence[float], y: Callable[[float], float], suffix: str) -> str:
    return "".join(
        f'<line class="grid" x1="{_LEFT}" x2="{_WIDTH - _RIGHT}" y1="{y(t):.1f}" y2="{y(t):.1f}"/>'
        f'<text class="tick" x="{_LEFT - 8}" y="{y(t) + 4:.1f}" text-anchor="end">'
        f"{number(t)}{escape(suffix)}</text>"
        for t in ticks
    )


def line_chart(title: str, x: Sequence[float], series: Sequence[Series], suffix: str = "") -> str:
    """Values over elapsed seconds. ``None`` leaves a gap rather than a false zero."""
    known = [v for s in series for v in s.values if v is not None]
    if not x or not known:
        return '<p class="empty">No data.</p>'
    ticks = nice_ticks(max(known))
    x_ticks = [t for t in nice_ticks(x[-1], 6) if t <= x[-1] * (1 + 1e-9)]

    def px(value: float) -> float:
        return _LEFT + value / x[-1] * _PLOT_W

    def py(value: float) -> float:
        return _TOP + (1 - value / ticks[-1]) * _PLOT_H

    parts = [_y_axis(ticks, py, suffix)]
    parts += [
        f'<text class="tick" x="{px(t):.1f}" y="{_HEIGHT - 12}" text-anchor="middle">'
        f"{number(t)}s</text>"
        for t in x_ticks
    ]
    for index, item in enumerate(series, start=1):
        path, pen_down = [], False
        points = list(zip(x, item.values, strict=True))
        for position, (when, value) in enumerate(points):
            if value is None:
                pen_down = False
                continue
            path.append(f"{'L' if pen_down else 'M'}{px(when):.1f} {py(value):.1f}")
            following = points[position + 1][1] if position + 1 < len(points) else None
            if not pen_down and following is None:
                path.append("h0.01")  # a lone point is drawn as a dot by the round cap
            pen_down = True
        parts.append(f'<path class="line s{index}" d="{" ".join(path)}"/>')
    parts.append(f'<line class="cross" y1="{_TOP}" y2="{_TOP + _PLOT_H}" visibility="hidden"/>')
    payload = {
        "x": x,
        "left": _LEFT,
        "width": _PLOT_W,
        "suffix": suffix,
        "series": [{"name": s.name, "values": s.values} for s in series],
    }
    data = f' tabindex="0" class="hover" data-chart="{escape(json.dumps(payload))}"'
    return _frame(title, "".join(parts), data)


def column_chart(title: str, columns: Sequence[tuple[str, int]]) -> str:
    if not columns:
        return '<p class="empty">No data.</p>'
    ticks = nice_ticks(max(count for _, count in columns))
    slot = _PLOT_W / len(columns)
    width = min(_MAX_BAR, slot - 2)
    base = _TOP + _PLOT_H
    every = max(1, math.ceil(len(columns) * 44 / _PLOT_W))  # keep labels from touching
    total = sum(count for _, count in columns)

    def py(value: float) -> float:
        return _TOP + (1 - value / ticks[-1]) * _PLOT_H

    parts = [_y_axis(ticks, py, "")]
    for index, (label, count) in enumerate(columns):
        left = _LEFT + slot * index
        middle = left + slot / 2
        height = base - py(count)
        radius = min(4.0, height, width / 2)
        tip = f"{escape(label)}: {count:,} ({count / total:.1%})"
        parts.append(
            f'<g class="bar" tabindex="0" data-tip="{tip}">'
            f'<rect class="hit" x="{left:.1f}" y="{_TOP}" width="{slot:.1f}" height="{_PLOT_H}"/>'
        )
        if count:
            parts.append(
                f'<path class="fill" d="M{middle - width / 2:.1f} {base}v{-(height - radius):.2f}'
                f"q0 {-radius:.2f} {radius:.2f} {-radius:.2f}h{width - 2 * radius:.2f}"
                f'q{radius:.2f} 0 {radius:.2f} {radius:.2f}v{height - radius:.2f}z"/>'
            )
        parts.append("</g>")
        if index % every == 0:
            parts.append(
                f'<text class="tick" x="{middle:.1f}" y="{_HEIGHT - 12}" text-anchor="middle">'
                f"{escape(label.removesuffix(' ms'))}</text>"
            )
    return _frame(title, "".join(parts))
