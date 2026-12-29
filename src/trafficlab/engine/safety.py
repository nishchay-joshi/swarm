"""Guard against accidentally loading a system that is not on this machine."""

import ipaddress
from urllib.parse import urlsplit

from trafficlab.config.models import Config
from trafficlab.limits import Gcra

_CONFIRM_ABOVE_RPS = 100
_CONFIRM_ABOVE_S = 600
# Bursts this long may exceed the ceiling, so that late timers do not lower the rate.
_CEILING_BURST_S = 0.05


def is_loopback(url: str) -> bool:
    host = (urlsplit(url).hostname or "").rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def needs_confirmation(config: Config) -> bool:
    if is_loopback(config.target.base_url):
        return False
    total_s = config.test.duration_s + config.test.warmup_s
    peak = config.peak_rps()
    # The rate of virtual users cannot be known in advance, so always ask.
    return peak is None or peak > _CONFIRM_ABOVE_RPS or total_s > _CONFIRM_ABOVE_S


def build_limiter(config: Config) -> Gcra | None:
    """The configured limiter, or for virtual users one that enforces the hard ceiling."""
    if config.rate_limiter is not None:
        return config.rate_limiter.build()
    if config.workload.virtual_users is None:
        return None  # validation has already checked the peak rate
    ceiling = config.safety.max_rate_rps
    return Gcra(ceiling, burst=max(1, int(ceiling * _CEILING_BURST_S)))
