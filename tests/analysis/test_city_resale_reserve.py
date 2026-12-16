from itertools import combinations

import pytest

from scripts.analysis.city_resale_reserve import action, audit


def test_disjoint_votes_and_exact_random_subsets():
    outside = [-2, 0, 2]
    rest = [-2]
    remote = [-2, 0, -1]
    p, q = action(-1, outside, rest, remote)
    assert q["pair"] == "01" and p["B"] == p["H"] == p["P"] == p["F"] == 0.5
    assert p["C"] == p["D"] == -1
    choices = list(combinations(outside + rest + remote, len(outside)))
    ok = sum(all(sum(v) <= x for x in (0, *v)) for v in choices)
    assert q["random"] == ok / len(choices)


def test_one_negative_vote_and_strict_decline_are_not_enough():
    p, _ = action(2, [0, 0], [], [-2, 1])
    assert p["D"] == p["H"] == -1 and p["B"] == 2
    with pytest.raises(ValueError, match="empty voter"):
        action(2, [], [], [0])


def test_market_batch_cannot_pick_cities_with_same_direction():
    def row(b):
        return {
            "forecast_sign": {"N": 1, "B": b},
            "vote": {"pair": "01", "random": 0.5},
            "observed_sign": 1,
        }

    with pytest.raises(ValueError, match="different calls"):
        audit([{"origin": "2018-01-12", "cities": {"a": row(1), "b": row(-1)}}])
