"""Decide, per scheduled request, whether to inject a fault."""

import math
import random

from trafficlab.failures.config import (
    DelayDistribution,
    FailureInjectionConfig,
    LatencyInjectionConfig,
)
from trafficlab.models import Fault, FaultKind


class FaultPlanner:
    """Called once per arrival, in order, so a seed gives the same faults on every run."""

    def __init__(self, config: FailureInjectionConfig, rng: random.Random) -> None:
        self._config = config
        self._rng = rng
        self._table = [
            (FaultKind.REQUEST_FAILURE, config.request_failure_probability),
            (FaultKind.TIMEOUT, config.timeout_probability),
            (FaultKind.CONNECTION_ERROR, config.connection_error_probability),
            (FaultKind.HTTP_ERROR, config.http_error_probability),
        ]

    def plan(self, offset_s: float) -> Fault | None:
        """``offset_s`` is the intended time from the start of measurement (negative: warmup).

        A request that is made to fail gets no extra delay.
        """
        point = self._rng.random()
        for kind, probability in self._table:
            if point < probability:
                status = None
                if kind is FaultKind.HTTP_ERROR:
                    status = self._rng.choice(self._config.http_error_statuses)
                return Fault(kind, status=status)
            point -= probability
        delay_s = self._delay_s(offset_s)
        return Fault(FaultKind.LATENCY, delay_s=delay_s) if delay_s else None

    def _delay_s(self, offset_s: float) -> float:
        delay_ms = 0.0
        latency = self._config.latency
        if latency and self._rng.random() < latency.probability:
            delay_ms += _draw_ms(latency, self._rng)
        spikes = self._config.latency_spikes
        if spikes and offset_s >= 0:
            position = offset_s % spikes.every_s
            if position >= spikes.every_s - spikes.length_s:
                delay_ms += spikes.delay_ms
        return delay_ms / 1000


def _draw_ms(config: LatencyInjectionConfig, rng: random.Random) -> float:
    match config.distribution:
        case DelayDistribution.FIXED:
            delay_ms = config.delay_ms
        case DelayDistribution.LOGNORMAL:
            delay_ms = rng.lognormvariate(math.log(config.delay_ms), config.shape or 1.0)
        case DelayDistribution.PARETO:
            delay_ms = config.delay_ms * rng.paretovariate(config.shape or 1.5)
    return min(delay_ms, config.max_ms)
