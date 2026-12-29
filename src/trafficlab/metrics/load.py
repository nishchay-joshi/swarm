"""Time-weighted view of how full the executor is."""

from typing import Any


class LoadGauge:
    """Integrates in-flight and queued counts over the measured window.

    Averages are weighted by time, unlike the once-a-second samples in the timeline, which
    can miss short queues entirely.
    """

    def __init__(self, max_in_flight: int, measure_from: float) -> None:
        self._max_in_flight = max_in_flight
        self._since = measure_from
        self._in_flight = 0
        self._queued = 0
        self._closed = False
        self._total_s = 0.0
        self._in_flight_s = 0.0
        self._queued_s = 0.0
        self._saturated_s = 0.0
        self._peak_in_flight = 0
        self._peak_queued = 0
        self._peak_admitted = 0

    def update(self, now: float, in_flight: int, queued: int) -> None:
        """Report a change. The previous values are taken to have held until ``now``."""
        if self._closed:
            return
        if now > self._since:
            elapsed = now - self._since
            self._total_s += elapsed
            self._in_flight_s += elapsed * self._in_flight
            self._queued_s += elapsed * self._queued
            if self._in_flight + self._queued >= self._max_in_flight:
                self._saturated_s += elapsed
            self._peak_in_flight = max(self._peak_in_flight, self._in_flight)
            self._peak_queued = max(self._peak_queued, self._queued)
            self._peak_admitted = max(self._peak_admitted, self._in_flight + self._queued)
            self._since = now
        self._in_flight, self._queued = in_flight, queued

    def close(self, now: float) -> None:
        """End the window, so that draining does not count."""
        self.update(now, self._in_flight, self._queued)
        self._closed = True

    def summary(self) -> dict[str, Any]:
        total = self._total_s
        return {
            "max_in_flight": self._max_in_flight,
            "admitted_peak": self._peak_admitted,
            "queue_mean": self._queued_s / total if total else 0.0,
            "queue_peak": self._peak_queued,
            "in_flight_mean": self._in_flight_s / total if total else 0.0,
            "in_flight_peak": self._peak_in_flight,
            "saturated_s": self._saturated_s,
            "saturated_fraction": self._saturated_s / total if total else 0.0,
        }
