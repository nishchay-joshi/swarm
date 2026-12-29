"""Exception hierarchy. Messages must never contain secret values."""


class SwarmError(Exception):
    """Base class for errors that are reported to the user."""


class ConfigError(SwarmError):
    """The workload configuration is missing, malformed or unsafe."""


class ReportError(SwarmError):
    """A saved report cannot be read."""
