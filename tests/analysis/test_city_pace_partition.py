from fractions import Fraction
from itertools import combinations

import pytest

from scripts.analysis.run_city_pace_partition import probability, random_effects


@pytest.mark.parametrize("a,b", [(2, 2), (4, 6), (5, 4)])
def test_exact_fraction_matches_all_assignments(a, b):
    for k in range(a + b + 1):
        choices = list(combinations(range(a + b), a))
        wins = 0
        for group in choices:
            i = len(set(group) & set(range(k)))
            wins += int((i > a / 2) != (k - i > b / 2))
        assert probability(a, b, k) == Fraction(wins, len(choices))
        assert probability(b, a, k) == probability(a, b, k)
    with pytest.raises(ValueError):
        probability(a, b, a + b + 1)


def test_same_fixed_panel_for_every_city_and_month():
    def event(t, sign):
        cell = {
            "observed_sign": sign,
            "forecast_pct": {"M": -1, "N": 2},
            "split": {
                "group": 0,
                "mask": 3,
                "a": 2,
                "b": 2,
                "count": 2,
                "chance": [1, 3],
            },
        }
        return {
            "origin": t,
            "reference_month": "input",
            "cities": {"a": cell, "b": cell},
        }

    ws = [event("2021-01-12", -1), event("2021-06-12", 1), event("2021-12-12", -1)]
    r = random_effects(ws, [[3, 5, 6, 9, 10, 12]])
    assert r["increments"] == [0, 2] and r["after_two"] == 0
    assert r["at_least_observed"] == 2
    assert r["perfect_at_least_observed"] == 0
    assert (
        r["distribution"]["net"]["exact"] == r["distribution"]["net"]["mean"] == 2 / 3
    )
