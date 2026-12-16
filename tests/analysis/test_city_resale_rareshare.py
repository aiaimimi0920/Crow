from datetime import date
from fractions import Fraction

import pytest

from scripts.analysis.city_resale_rareshare import (
    actions,
    amounts,
    evaluate,
    ranking,
    winner,
)


def test_rare_month_contributes_one_vote_and_prefix_is_exactly_24():
    paths = {k: [990] * 27 for k in "abcde"}
    paths["a"][23] = 1001
    paths["b"][23] = 1002
    paths["a"][24] = 1003
    paths["b"][24] = 1001
    x = amounts(paths)
    assert x["both"]["a"] == Fraction(1, 4)
    assert x["unscaled"]["a"] == 3
    assert x["new"]["a"] == Fraction(3, 4)
    assert x["plain"]["a"] == 1
    assert winner(x["old"]) == "b"
    with pytest.raises(ValueError, match="27 months"):
        amounts({"a": [1001] * 26})


def test_half_declining_is_not_enough_and_zero_is_not_a_leader():
    x = amounts({"a": [1010] * 27, "b": [1000] * 27, "c": [999] * 27, "d": [999] * 27})
    assert not x["old"] and not x["new"] and winner(x["both"]) is None
    assert winner(x["plain"]) == "a"
    assert winner({"a": 1, "b": 1}) is None


def test_only_candidates_with_net_gain_can_act_and_leadership_is_pool_wide():
    paths = {"a": [1000, 1000, 1001], "b": [1000, 1000, 1000]}
    leaders = dict.fromkeys(["new", "old", "early", "late", "plain"], "a")
    assert actions(paths, leaders, paths) == {"a": "PABCD"}
    assert actions(paths, {**leaders, "old": "b"}, paths) == {"a": "ACD"}
    assert actions(paths, leaders, ["b"]) == {}


def test_tied_ranks_share_one_seat_but_cannot_split_the_prefix():
    y = {"a": 1, "b": -1, "c": 1}
    assert ranking({"a": 1, "b": 1, "c": 0}, y) == [0.5, 1]
    assert ranking({"a": 1, "b": 1, "c": 0}, {**y, "c": -1}) == [0.5, 0]


def test_same_prices_and_forecasts_different_outcomes_change_only_diagnostic():
    dates = [date(2020, 1, i) for i in range(1, 28)]
    cal = {d: (d, {"a": 1001, "b": 999, "c": 999}) for d in dates}

    def run(y):
        w = {
            "cities": {
                k: {"forecast_sign": {"J": -1}, "observed_sign": y} for k in "abc"
            }
        }
        return evaluate(w, cal, dates, set("abc"))

    hit, positive = run(1)
    miss, negative = run(-1)
    assert hit == miss == {"a": "PABCD"}
    assert positive["rises"] == 3 and negative["rises"] == 0
    del cal[dates[0]]
    with pytest.raises(ValueError, match="incomplete"):
        run(1)
