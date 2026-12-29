"""Hot-path value types (plain slotted dataclasses, not Pydantic)."""

from trafficlab.models.outcome import Fault, FaultKind, Job, Origin, Outcome

__all__ = ["Fault", "FaultKind", "Job", "Origin", "Outcome"]
