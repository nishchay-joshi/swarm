"""Exception hierarchy. Messages must never contain secret values."""


class TrafficLabError(Exception):
    """Base class for errors that are reported to the user."""


class ConfigError(TrafficLabError):
    """The workload configuration is missing, malformed or unsafe."""


class ReportError(TrafficLabError):
    """A saved report cannot be read."""
