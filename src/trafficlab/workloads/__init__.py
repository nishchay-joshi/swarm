"""Workload shape: what rate is wanted when, and which endpoint each request hits."""

from trafficlab.workloads.profiles import ConstantProfile, Profile
from trafficlab.workloads.segment import Segment

__all__ = ["ConstantProfile", "Profile", "Segment"]
