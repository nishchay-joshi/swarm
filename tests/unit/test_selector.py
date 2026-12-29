import random
from collections import Counter

import pytest
from hypothesis import given
from hypothesis import strategies as st

from trafficlab.workloads.selector import WeightedSelector


def test_frequencies_match_weights_within_one_point() -> None:
    selector = WeightedSelector([70, 20, 10], random.Random(3))
    counts = Counter(selector.pick() for _ in range(100_000))

    assert [counts[i] / 1000 for i in range(3)] == pytest.approx([70, 20, 10], abs=1)


def test_same_seed_gives_same_sequence() -> None:
    first = WeightedSelector([1, 2], random.Random(5))
    second = WeightedSelector([1, 2], random.Random(5))

    assert [first.pick() for _ in range(100)] == [second.pick() for _ in range(100)]


@pytest.mark.parametrize("weights", [[], [0], [1, -1], [float("nan")]])
def test_invalid_weights_are_rejected(weights: list[float]) -> None:
    with pytest.raises(ValueError, match="positive"):
        WeightedSelector(weights, random.Random(1))


@given(st.lists(st.floats(min_value=1e-6, max_value=1e6), min_size=1, max_size=20))
def test_picks_are_always_valid_indices(weights: list[float]) -> None:
    selector = WeightedSelector(weights, random.Random(1))

    assert all(0 <= selector.pick() < len(weights) for _ in range(50))
