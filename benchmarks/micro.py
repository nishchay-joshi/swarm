"""Cost of single hot-path operations, without any network.

Run: python benchmarks/micro.py
"""

import platform
import random
import statistics
import timeit
from collections.abc import Callable
from functools import partial

from trafficlab.config.models import ArrivalProcess
from trafficlab.engine.scheduler import arrival_offsets
from trafficlab.metrics import LatencyHistogram
from trafficlab.workloads import Segment

OPERATIONS = 200_000


def measure(name: str, run: Callable[[], object], operations: int = OPERATIONS) -> None:
    samples = [t / operations * 1e6 for t in timeit.repeat(run, number=1, repeat=5)]
    spread = max(samples) - min(samples)
    print(f"{name:32} median {statistics.median(samples):8.3f} us/op  spread {spread:.3f}")


def main() -> None:
    print(f"Python {platform.python_version()} on {platform.system()} {platform.machine()}")
    segments = [Segment(OPERATIONS / 1000, 1000, 1000)]
    for process in ArrivalProcess:
        run = partial(lambda p: sum(arrival_offsets(segments, p, random.Random(1))), process)
        measure(f"schedule arrival ({process})", run)
    rng = random.Random(1)
    values = [rng.lognormvariate(-4, 1) for _ in range(OPERATIONS)]
    histogram = LatencyHistogram()

    def record_all() -> None:
        for value in values:
            histogram.record(value)

    measure("record latency", record_all)
    measure("query 5 percentiles", lambda: [histogram.summary() for _ in range(20)], 20)


if __name__ == "__main__":
    main()
