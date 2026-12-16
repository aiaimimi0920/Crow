from collections import Counter
from itertools import combinations

import pytest

from scripts.analysis.city_resale_churn import action, draws


def test_silence_is_different_from_offsetting_votes():
    p, v = action(2, [0, 0], [0, 0, 2])
    assert p["B"] == p["D"] == p["C"] == -1 and p["F"] == 2
    assert v["kind"] == "silent" and not v["fragile"]
    p, v = action(-2, [2, -2], [2, -2])
    assert p["B"] == p["C"] == -2 and p["D"] == 1
    assert v["kind"] == "cancel" and v["fragile"]


def test_fragile_negative_and_one_voter_boundary():
    p, v = action(-2, [-2, 1], [-2, 1])
    assert p["L"] == 1 and p["B"] == -2 and v["fragile"]
    p, v = action(-2, [-2, 1, -1], [-2, 1, -1])
    assert p["B"] == 1 and not v["fragile"]


@pytest.mark.parametrize("size", range(1, 9))
def test_exact_marginals_against_individual_draws(size):
    votes = [-2, -2, -1, 0, 0, 1, 2, 2]
    c = Counter(votes)
    result = draws(tuple(c[i] for i in range(-2, 3)), size)
    choices = list(combinations(votes, size))
    assert result["D"] == sum(sum(v) <= 0 for v in choices) / len(choices)
    assert result["B"] == sum(
        sum(v) <= 0 and all(sum(v) - x <= 0 for x in v) for v in choices
    ) / len(choices)
