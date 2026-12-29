"""Deliberate, client-side faults. They never reach the backend or its statistics."""

from swarm.failures.config import FailureInjectionConfig
from swarm.failures.handler import injecting_handler
from swarm.failures.planner import FaultPlanner

__all__ = ["FailureInjectionConfig", "FaultPlanner", "injecting_handler"]
