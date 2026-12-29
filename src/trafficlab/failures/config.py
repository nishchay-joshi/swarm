"""Failure injection settings."""

from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, model_validator

from trafficlab.models.strict import PositiveFloat, StrictModel

Probability = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class DelayDistribution(StrEnum):
    FIXED = "fixed"
    LOGNORMAL = "lognormal"
    PARETO = "pareto"


class LatencyInjectionConfig(StrictModel):
    """Extra delay before sending. Lognormal and Pareto are heavy-tailed."""

    probability: Probability
    delay_ms: PositiveFloat  # fixed value, lognormal median, or Pareto minimum
    distribution: DelayDistribution = DelayDistribution.FIXED
    shape: PositiveFloat | None = None  # lognormal sigma (default 1) or Pareto alpha (1.5)
    max_ms: PositiveFloat = 10_000.0

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.shape is not None and self.distribution is DelayDistribution.FIXED:
            raise ValueError("shape has no meaning for a fixed delay")
        if self.delay_ms > self.max_ms:
            raise ValueError("delay_ms must not exceed max_ms")
        return self


class LatencySpikeConfig(StrictModel):
    """For the last ``length_s`` of every ``every_s``, delay all requests."""

    every_s: PositiveFloat
    length_s: PositiveFloat
    delay_ms: PositiveFloat

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.length_s >= self.every_s:
            raise ValueError("length_s must be shorter than every_s")
        return self


class FailureInjectionConfig(StrictModel):
    enabled: bool = True
    request_failure_probability: Probability = 0.0
    timeout_probability: Probability = 0.0
    connection_error_probability: Probability = 0.0
    http_error_probability: Probability = 0.0
    http_error_statuses: list[Annotated[int, Field(ge=400, le=599)]] = Field(
        default=[500, 502, 503], min_length=1
    )
    latency: LatencyInjectionConfig | None = None
    latency_spikes: LatencySpikeConfig | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        total = (
            self.request_failure_probability
            + self.timeout_probability
            + self.connection_error_probability
            + self.http_error_probability
        )
        if total > 1 + 1e-9:
            raise ValueError("failure probabilities must not add up to more than 1")
        return self

    @property
    def max_delay_s(self) -> float:
        delay_ms = self.latency.max_ms if self.latency else 0.0
        delay_ms += self.latency_spikes.delay_ms if self.latency_spikes else 0.0
        return delay_ms / 1000
