import asyncio
import ctypes
import sys
import time
from typing import Any

import pytest

from swarm.engine import timers
from swarm.engine.timers import fine_timers


async def test_timers_are_fine_enough_for_steady_pacing() -> None:
    """Regression: Windows timers fired up to 15.6 ms late, so steady rates left in clumps."""
    overshoots = []
    with fine_timers() as slack_s:
        for _ in range(100):
            started = time.perf_counter()
            await asyncio.sleep(0.003)
            overshoots.append(time.perf_counter() - started - 0.003)

    assert slack_s <= 0.002
    assert sorted(overshoots)[50] < 0.004


class FakeWindows:
    """Records what would be asked of Windows, so the calls are checked on any system."""

    def __init__(self, begin_result: int = 0) -> None:
        self.begin_result = begin_result
        self.calls: list[Any] = []
        self.GetCurrentProcess = _Function(lambda: -1)
        self.SetProcessInformation = _Function(self._set_information)

    def timeBeginPeriod(self, period: int) -> int:
        self.calls.append(("begin", period))
        return self.begin_result

    def timeEndPeriod(self, period: int) -> int:
        self.calls.append(("end", period))
        return 0

    def _set_information(self, process: int, kind: int, pointer: Any, size: int) -> int:
        state = pointer._obj
        assert (process, kind, size, state.Version) == (-1, 4, 12, 1)
        self.calls.append(("throttle", state.ControlMask, state.StateMask))
        return 1


class _Function:
    """Callable that accepts the attributes ctypes functions have."""

    def __init__(self, function: Any) -> None:
        self._function = function

    def __call__(self, *args: Any) -> Any:
        return self._function(*args)


def test_windows_is_asked_for_fine_timers_and_released_even_after_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: without the throttling opt-out, Windows 11 ignored the timer request."""
    windows = FakeWindows()
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "WinDLL", lambda name: windows, raising=False)

    with pytest.raises(KeyError), fine_timers() as slack_s:
        assert slack_s == timers.FINE_SLACK_S
        raise KeyError

    assert windows.calls == [("begin", 1), ("throttle", 5, 0), ("throttle", 0, 0), ("end", 1)]


def test_refused_timers_fall_back_to_the_coarse_slack(monkeypatch: pytest.MonkeyPatch) -> None:
    windows = FakeWindows(begin_result=97)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "WinDLL", lambda name: windows, raising=False)

    with fine_timers() as slack_s:
        assert slack_s == timers.COARSE_SLACK_S

    assert windows.calls == [("begin", 1)]
