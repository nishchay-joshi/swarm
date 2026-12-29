"""Parse the ``Server-Timing`` response header (timing as reported by the server)."""

import math


def parse_server_timing(header: str | None) -> float | None:
    """Return the ``total`` metric's duration in ms, else the first duration, else None."""
    first: float | None = None
    for metric in (header or "").split(","):
        name, *params = (part.strip() for part in metric.split(";"))
        for param in params:
            key, _, raw = param.partition("=")
            if key.strip().lower() != "dur":
                continue
            try:
                value = float(raw.strip().strip('"'))
            except ValueError:
                continue
            if not (math.isfinite(value) and value >= 0):
                continue
            if name.lower() == "total":
                return value
            first = value if first is None else first
    return first
