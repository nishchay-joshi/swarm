"""High dynamic range histogram of durations: 1 µs to 1 hour at 3 significant figures."""

from bisect import bisect_left
from collections import Counter
from collections.abc import Iterator
from typing import Any

PERCENTILES = (50.0, 90.0, 95.0, 99.0, 99.9)
# A percentile is flagged unreliable with fewer than this many samples above it.
_MIN_TAIL_SAMPLES = 10
_MAX_US = 3_600_000_000
# Values keep their top 11 bits, so a bucket is at most 1/1024 of its value wide.
_KEPT_BITS = 11
# Reported bands: 20 per factor of ten (the R20 preferred numbers), about 12% wide each.
_R20: tuple[float, ...] = (1, 1.12, 1.25, 1.4, 1.6, 1.8, 2, 2.24, 2.5, 2.8)
_R20 += (3.15, 3.55, 4, 4.5, 5, 5.6, 6.3, 7.1, 8, 9)
BUCKET_BOUNDS_MS = tuple(round(m * 10.0**e, 4) for e in range(-1, 5) for m in _R20)


class LatencyHistogram:
    """Uses the HDR bucket layout but stores only occupied buckets.

    An empty histogram is therefore almost free. That matters because one is created every
    second while requests are in flight, and any pause of the event loop looks like latency.
    There are at most about 24,000 buckets, however many values are recorded.
    """

    def __init__(self) -> None:
        self._counts: Counter[int] = Counter()  # smallest value of a bucket -> count
        self.count = 0
        self._total_us = 0
        self._min_us = _MAX_US
        self._max_us = 0

    def record(self, seconds: float) -> None:
        value = min(_MAX_US, max(0, round(seconds * 1e6)))
        shift = max(0, value.bit_length() - _KEPT_BITS)
        self._counts[value >> shift << shift] += 1
        self.count += 1
        self._total_us += value
        if value < self._min_us:
            self._min_us = value
        if value > self._max_us:
            self._max_us = value

    def merge(self, other: "LatencyHistogram") -> None:
        self._counts.update(other._counts)
        self.count += other.count
        self._total_us += other._total_us
        self._min_us = min(self._min_us, other._min_us)
        self._max_us = max(self._max_us, other._max_us)

    def percentiles_ms(self, percentiles: tuple[float, ...]) -> list[float | None]:
        """Values for percentiles given in ascending order, in one pass."""
        if not self.count:
            return [None] * len(percentiles)
        results: list[float | None] = []
        buckets = self._upper_bounds()
        value, seen = next(buckets)
        for percentile in percentiles:
            rank = max(1, percentile / 100 * self.count - 1e-6)
            while seen < rank:
                value, count = next(buckets)
                seen += count
            results.append(value / 1000)
        return results

    def percentile_ms(self, percentile: float) -> float | None:
        return self.percentiles_ms((percentile,))[0]

    def _upper_bounds(self) -> Iterator[tuple[int, int]]:
        """Occupied buckets in order, as (largest value, count)."""
        for low, count in sorted(self._counts.items()):
            width = 1 << max(0, low.bit_length() - _KEPT_BITS)
            yield min(low + width - 1, self._max_us), count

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
        for p, value in zip(PERCENTILES, self.percentiles_ms(PERCENTILES), strict=True):
            result[f"p{p:g}_ms"] = value
        result["low_sample_percentiles"] = [
            f"p{p:g}" for p in PERCENTILES if not self.is_reliable(p)
        ]
        return result

    def buckets(self) -> list[dict[str, float | int | None]]:
        """Counts per latency band; ``le_ms`` None is the overflow band."""
        counts = [0] * (len(BUCKET_BOUNDS_MS) + 1)
        for value_us, count in self._upper_bounds():
            counts[bisect_left(BUCKET_BOUNDS_MS, value_us / 1000)] += count
        bounds: list[float | None] = [*BUCKET_BOUNDS_MS, None]
        return [{"le_ms": b, "count": c} for b, c in zip(bounds, counts, strict=True) if c]
