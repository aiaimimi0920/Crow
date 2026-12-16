from collections import Counter
from fractions import Fraction
from itertools import combinations

import pytest

from scripts.analysis.city_resale_votesize import (
    chance,
    choose,
    expected,
    probabilities,
)


@pytest.mark.parametrize("both", [False, True])
def test_enumerate_small_partitions(both):
    for n in range(2, 9):
        for take in range(1, n):
            for votes in range(n + 1):
                xs = list(combinations([1] * votes + [0] * (n - votes), take))
                good = sum(
                    2 * sum(x) > take and (not both or 2 * (votes - sum(x)) > n - take)
                    for x in xs
                )
                assert chance(n, votes, take, both) == Fraction(good, len(xs))


def test_ties_and_minimum_joint_threshold():
    assert chance(51, 26, 15, True) == 0
    assert 0 < chance(51, 27, 15, True) < 1
    assert probabilities(51, 16, 51, 8)["local15"] == 0
    assert probabilities(15, 52, 7, 52)["away36"] == 0
    with pytest.raises(ValueError):
        chance(10, 11, 3)


def test_target_does_not_count_as_ally():
    f, p = choose(1, Counter({1: 1, -1: 15}), Counter({1: 1, -1: 51}))
    assert f["P"] == 1 and f["M"] == -0.5
    assert p["away16"] == 1


def test_disagreement_requires_two_ally_groups():
    f, _ = choose(-2, Counter({-1: 2, 1: 14}), Counter({1: 51, -1: 1}))
    assert f["P"] == f["M"] == 1
    f, _ = choose(-2, Counter({-1: 2, 1: 14}), Counter({1: 51, 0: 1}))
    assert f["P"] == -2 and f["M"] == 1


def test_no_market_or_direction():
    for l, away in [(0, Counter({1: 52})), (1, Counter())]:
        f, p = choose(l, Counter({l: 1}), away)
        assert set(f.values()) == {l} and not p


def test_expected_mae_uses_all_origins():
    row = {
        "forecast_pct": {"L": 2},
        "forecast_sign": {"L": 1},
        "probabilities": {"small": 0.5},
        "observed_pct": -1,
        "observed_sign": -1,
    }
    z = expected([row, {**row, "probabilities": {}}])["small"]
    assert z["net"] == 0.5 and z["mae_delta_pp"] == -0.75
