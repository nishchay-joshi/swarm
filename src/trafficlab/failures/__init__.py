"""Deliberate, client-side faults. They never reach the backend or its statistics."""

from trafficlab.failures.config import FailureInjectionConfig
from trafficlab.failures.handler import injecting_handler
from trafficlab.failures.planner import FaultPlanner

__all__ = ["FailureInjectionConfig", "FaultPlanner", "injecting_handler"]
