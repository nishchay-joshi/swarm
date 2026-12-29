"""Aggregate outcomes into totals, per-endpoint figures and a one-row-per-interval timeline."""

from collections import Counter
from dataclasses import dataclass

from trafficlab.metrics.histogram import LatencyHistogram
from trafficlab.models import FaultKind, Origin, Outcome


@dataclass(slots=True)
class Counts:
    """``offered == successful + failed + injected + dropped + cancelled`` once a run has ended."""

    offered: int = 0
    successful: int = 0
    unexpected_status: int = 0
    transport_errors: int = 0
    timeouts: int = 0
    injected: int = 0  # made to fail on purpose; never sent
    dropped: int = 0
    cancelled: int = 0
    bytes_received: int = 0

    @property
    def failed(self) -> int:
        return self.unexpected_status + self.transport_errors + self.timeouts

    @property
    def completed(self) -> int:
        return self.successful + self.failed

    def add(self, outcome: Outcome) -> None:
        self.offered += 1
        self.bytes_received += outcome.bytes_received
        match outcome.origin:
            case Origin.SERVER if outcome.success:
                self.successful += 1
            case Origin.SERVER:
                self.unexpected_status += 1
            case Origin.TRANSPORT:
                self.transport_errors += 1
            case Origin.CLIENT_TIMEOUT:
                self.timeouts += 1
            case Origin.DROPPED:
                self.dropped += 1
            case Origin.CANCELLED:
                self.cancelled += 1
            case Origin.INJECTED:
                self.injected += 1


@dataclass(frozen=True, slots=True)
class TimelineRow:
    elapsed_s: float  # end of the interval, from the start of measurement
    completed: int
    failed: int
    injected: int
    dropped: int
    throughput_rps: float
    p50_ms: float | None
    p95_ms: float | None
    p99_ms: float | None
    in_flight: int  # sampled at the end of the interval
    queued: int


class Recorder:
    """Latency runs from the intended send time, so queueing and lag are included.

    It covers server responses and client timeouts (which took at least that long);
    fast transport failures are excluded so they cannot flatter the percentiles.
    Injected delays are subtracted; ``experienced`` keeps them, and injected timeouts too.
    Outcomes intended before ``measure_from`` belong to warmup and are ignored.
    """

    def __init__(self, endpoints: int, measure_from: float) -> None:
        self.measure_from = measure_from
        self.totals = Counts()
        self.per_endpoint = [Counts() for _ in range(endpoints)]
        self.endpoint_latency = [LatencyHistogram() for _ in range(endpoints)]
        self.latency = LatencyHistogram()
        self.experienced = LatencyHistogram()
        self.service_time = LatencyHistogram()
        self.queue_wait = LatencyHistogram()
        self.scheduler_lag = LatencyHistogram()
        self.server_timing = LatencyHistogram()
        self.status_codes: Counter[int] = Counter()
        self.error_kinds: Counter[str] = Counter()
        self.injected_kinds: Counter[str] = Counter()
        self.injected_delay = LatencyHistogram()
        self.timeline: list[TimelineRow] = []
        self.last_finished = measure_from
        self._interval = Counts()
        self._interval_latency = LatencyHistogram()
        self._interval_start = measure_from

    def record(self, outcome: Outcome) -> None:
        job = outcome.job
        if job.intended < self.measure_from:
            return
        self.totals.add(outcome)
        self.per_endpoint[job.endpoint].add(outcome)
        self._interval.add(outcome)
        self.scheduler_lag.record(job.released - job.intended)
        if outcome.started is None or outcome.finished is None:
            return
        self.queue_wait.record(outcome.started - job.released)
        if outcome.origin is Origin.INJECTED:
            kind = outcome.error_kind or "unknown"
            self.injected_kinds[kind] += 1
            if kind == FaultKind.TIMEOUT:
                self.experienced.record(outcome.finished - job.intended)
            return
        self.last_finished = max(self.last_finished, outcome.finished)
        if outcome.injected_delay_s:
            self.injected_delay.record(outcome.injected_delay_s)
        if outcome.status is not None:
            self.status_codes[outcome.status] += 1
        if outcome.error_kind is not None:
            self.error_kinds[outcome.error_kind] += 1
        if outcome.server_timing_ms is not None:
            self.server_timing.record(outcome.server_timing_ms / 1000)
        if outcome.origin is not Origin.TRANSPORT:
            experienced = outcome.finished - job.intended
            latency = experienced - outcome.injected_delay_s
            self.experienced.record(experienced)
            self.latency.record(latency)
            self.endpoint_latency[job.endpoint].record(latency)
            self._interval_latency.record(latency)
            self.service_time.record(outcome.finished - outcome.started - outcome.injected_delay_s)

    def tick(self, now: float, in_flight: int, queued: int) -> TimelineRow | None:
        """Close the current interval. Returns None during warmup."""
        duration = now - self._interval_start
        if duration <= 0:
            return None
        counts, latency = self._interval, self._interval_latency
        row = TimelineRow(
            elapsed_s=now - self.measure_from,
            completed=counts.completed,
            failed=counts.failed,
            injected=counts.injected,
            dropped=counts.dropped,
            throughput_rps=counts.completed / duration,
            p50_ms=latency.percentile_ms(50),
            p95_ms=latency.percentile_ms(95),
            p99_ms=latency.percentile_ms(99),
            in_flight=in_flight,
            queued=queued,
        )
        self.timeline.append(row)
        self._interval, self._interval_latency = Counts(), LatencyHistogram()
        self._interval_start = now
        return row
