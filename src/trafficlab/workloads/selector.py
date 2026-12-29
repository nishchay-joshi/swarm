"""Weighted random choice with a seeded generator."""

import random
from bisect import bisect_right
from collections.abc import Sequence
from itertools import accumulate


class WeightedSelector:
    """Returns indices with probability proportional to their weights."""

    def __init__(self, weights: Sequence[float], rng: random.Random) -> None:
        if not weights or any(not w > 0 for w in weights):
            raise ValueError("weights must be a non-empty sequence of positive numbers")
        self._cumulative = list(accumulate(weights))
        self._rng = rng

    def pick(self) -> int:
        point = self._rng.random() * self._cumulative[-1]
        return min(bisect_right(self._cumulative, point), len(self._cumulative) - 1)
