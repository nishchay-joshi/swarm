"""Guard against accidentally loading a system that is not on this machine."""

import ipaddress
from urllib.parse import urlsplit

from trafficlab.config.models import Config

_CONFIRM_ABOVE_RPS = 100
_CONFIRM_ABOVE_S = 600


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
    return config.peak_rps() > _CONFIRM_ABOVE_RPS or total_s > _CONFIRM_ABOVE_S
