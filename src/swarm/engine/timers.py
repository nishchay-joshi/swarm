"""Timer precision. Only Windows needs help: its timers tick every 15.6 ms by default."""

import ctypes
import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager

# How late a timer may fire.
FINE_SLACK_S = 0.002
COARSE_SLACK_S = 0.016  # one default Windows tick

# Values from processthreadsapi.h.
_PROCESS_POWER_THROTTLING = 4
_THROTTLE_EXECUTION_SPEED = 0x1
_IGNORE_TIMER_RESOLUTION = 0x4

_log = logging.getLogger(__name__)


class _ThrottlingState(ctypes.Structure):
    _fields_ = (
        ("Version", ctypes.c_uint32),
        ("ControlMask", ctypes.c_uint32),
        ("StateMask", ctypes.c_uint32),
    )


@contextmanager
def fine_timers() -> Iterator[float]:
    """Give this process 1 ms timers for a while; yield the slack to allow for.

    Without them a steady rate leaves in clumps, once per tick. Two requests are needed:
    one for the timers, and one that stops Windows 11 from ignoring the first when the
    window is hidden. Both are undone on exit, because they cost battery life.
    """
    if sys.platform != "win32":
        yield FINE_SLACK_S
        return
    winmm = ctypes.WinDLL("winmm")
    if winmm.timeBeginPeriod(1) != 0:
        _log.warning("windows_fine_timers_unavailable expect up to 16 ms of scheduler lag")
        yield COARSE_SLACK_S
        return
    controlled = _THROTTLE_EXECUTION_SPEED | _IGNORE_TIMER_RESOLUTION
    try:
        if not _refuse_throttling(controlled):
            _log.warning("windows_throttling_unchanged keep the window visible during a run")
        yield FINE_SLACK_S
    finally:
        _refuse_throttling(0)  # let Windows decide again
        winmm.timeEndPeriod(1)


def _refuse_throttling(mechanisms: int) -> bool:
    """Switch the given mechanisms off for this process and leave the others to Windows."""
    if sys.platform != "win32":
        return False
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    kernel32.SetProcessInformation.argtypes = (
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_uint32,
    )
    state = _ThrottlingState(Version=1, ControlMask=mechanisms, StateMask=0)
    return bool(
        kernel32.SetProcessInformation(
            kernel32.GetCurrentProcess(),
            _PROCESS_POWER_THROTTLING,
            ctypes.byref(state),
            ctypes.sizeof(state),
        )
    )
