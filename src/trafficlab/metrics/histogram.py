"""HDR histogram of durations: 1 µs to 1 hour at 3 significant figures."""

from bisect import bisect_left
from typing import Any

from hdrh.histogram import HdrHistogram

PERCENTILES = (50.0, 90.0, 95.0, 99.0, 99.9)
# A percentile is flagged unreliable with fewer than this many samples above it.
_MIN_TAIL_SAMPLES = 10
_MAX_US = 3_600_000_000
BUCKET_BOUNDS_MS = tuple(m * 10.0**e for e in range(-1, 5) for m in (1, 2, 5))


class LatencyHistogram:
    def __init__(self) -> None:
        self._histogram = HdrHistogram(1, _MAX_US, 3)
        self.count = 0
        self._total_us = 0
        self._min_us = _MAX_US
        self._max_us = 0

    def record(self, seconds: float) -> None:
        value = min(_MAX_US, max(0, round(seconds * 1e6)))
        self._histogram.record_value(value)
        self.count += 1
        self._total_us += value
        self._min_us = min(self._min_us, value)
        self._max_us = max(self._max_us, value)

    def merge(self, other: "LatencyHistogram") -> None:
        self._histogram.add(other._histogram)
        self.count += other.count
        self._total_us += other._total_us
        self._min_us = min(self._min_us, other._min_us)
        self._max_us = max(self._max_us, other._max_us)

    def percentile_ms(self, percentile: float) -> float | None:
        if not self.count:
            return None
        value = self._histogram.get_value_at_percentile(percentile)
        return float(min(value, self._max_us)) / 1000

    def is_reliable(self, percentile: float) -> bool:
        return self.count * (100 - percentile) / 100 >= _MIN_TAIL_SAMPLES - 1e-6

    def summary(self) -> dict[str, Any]:
        """Milliseconds. All values are None when nothing was recorded."""
        empty = not self.count
        result: dict[str, Any] = {
            "count": self.count,
            "mean_ms": None if empty else self._total_us / self.count / 1000,
            "min_ms": None if empty else self._min_us / 1000,
            "max_ms": None if empty else self._max_us / 1000,
        }
        for p in PERCENTILES:
            result[f"p{p:g}_ms"] = self.percentile_ms(p)
        result["low_sample_percentiles"] = [
            f"p{p:g}" for p in PERCENTILES if not self.is_reliable(p)
        ]
        return result

    def buckets(self) -> list[dict[str, float | int | None]]:
        """Counts per 1-2-5 latency band; ``le_ms`` None is the overflow band."""
        counts = [0] * (len(BUCKET_BOUNDS_MS) + 1)
        for item in self._histogram.get_recorded_iterator():
            value_ms = item.value_iterated_to / 1000
            counts[bisect_left(BUCKET_BOUNDS_MS, value_ms)] += item.count_added_in_this_iter_step
        bounds: list[float | None] = [*BUCKET_BOUNDS_MS, None]
        return [{"le_ms": b, "count": c} for b, c in zip(bounds, counts, strict=True) if c]
