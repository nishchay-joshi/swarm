import asyncio
import time

from trafficlab.engine.clock import fine_timers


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
