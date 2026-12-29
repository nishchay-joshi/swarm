"""How late do timers fire on this machine, and does Swarm's fix help?

Run: python benchmarks/timers.py. Takes about 10 seconds. Mostly of interest on Windows.
"""

import asyncio
import platform
import time
from collections.abc import Awaitable, Callable

from swarm.engine.timers import fine_timers

ROUNDS = 200
SLEEP_S = 0.003


async def measure(name: str, sleep: Callable[[float], Awaitable[object]]) -> None:
    late_ms = []
    for _ in range(ROUNDS):
        started = time.perf_counter()
        await sleep(SLEEP_S)
        late_ms.append((time.perf_counter() - started - SLEEP_S) * 1000)
    late_ms.sort()
    print(
        f"{name:34} median {late_ms[ROUNDS // 2]:6.2f} ms   "
        f"p99 {late_ms[ROUNDS * 99 // 100]:6.2f} ms"
    )


async def thread_sleep(seconds: float) -> None:
    await asyncio.to_thread(time.sleep, seconds)


async def main() -> None:
    print(f"Python {platform.python_version()} on {platform.platform()}")
    print(f"Lateness of a {SLEEP_S * 1000:g} ms sleep:")
    await measure("asyncio, system default", asyncio.sleep)
    await measure("thread, system default", thread_sleep)
    with fine_timers():
        await measure("asyncio, with Swarm's fine timers", asyncio.sleep)
        await measure("thread, with Swarm's fine timers", thread_sleep)


if __name__ == "__main__":
    asyncio.run(main())
