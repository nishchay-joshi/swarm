"""Workload shape: what rate is wanted when, and which endpoint each request hits."""

from swarm.workloads.profiles import ConstantProfile, Profile
from swarm.workloads.segment import Segment

__all__ = ["ConstantProfile", "Profile", "Segment"]
