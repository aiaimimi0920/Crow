from datetime import date

import pytest

from scripts.analysis.city_five_panels import reconcile
from scripts.analysis.run_city_range import (
    BASKET,
    decide,
    diagnostics,
    majority,
    position,
    signals,
)


def test_midpoint_not_cumulative_and_start_included():
    assert position([100] * 6) == {"mid": 0, "change": 0}
    assert position([110, 93, 100, 100, 100, 100]) == {"mid": -1, "change": 1}
    assert position([90, 108, 100, 100, 100, 100]) == {"mid": 1, "change": -1}
    assert position([101, 100, 100, 100, 100, 100]) == {"mid": 1, "change": 1}
    with pytest.raises(ValueError):
        position([100] * 5 + [100.01])


def test_exact_midpoint_and_strict_majority():
    assert position([80, 112.5, 100, 100, 100, 100]) == {"mid": 0, "change": -1}
    rows = {k: {"mid": int(i < 8), "change": -int(i < 9)} for i, k in enumerate(BASKET)}
    assert majority(rows) == {"mid": 0, "change": -1}
    assert majority({}) == {}
    with pytest.raises(ValueError):
        majority({"other": rows[BASKET[0]]})


@pytest.mark.parametrize("s", [-1, 1])
def test_two_supporting_votes_are_needed_to_protect(s):
    old = dict.fromkeys("UFAQ", 2 * s)
    r = {"mid": -s, "change": s}
    votes = {"S": s, "W": 0, "C": 0}
    assert decide(old, r, r, votes)["forecast_pct"] == {
        **old,
        "B": -s,
        "T": -s,
        "S": -s,
        "M": -s,
        "N": 2 * s,
    }
    assert decide(old, r, r, {**votes, "C": s})["forecast_pct"] == {
        **old,
        "B": 2 * s,
        "T": -s,
        "S": 2 * s,
        "M": 2 * s,
        "N": 2 * s,
    }
    assert decide(old, r, {}, votes)["forecast_pct"]["M"] == 2 * s
    assert decide(old, {}, r, votes)["forecast_pct"]["S"] == 2 * s


def test_unpublished_and_incomplete_clocks():
    prices = {
        date(2018, i, 1): (date(2018, i + 1, 15), {"甲": 101.0}) for i in range(1, 8)
    }
    at = date(2018, 7, 15)
    assert signals(prices, ("甲",), date(2018, 5, 1), at) == {}
    assert signals(prices, ("甲",), date(2018, 6, 1), at)["甲"]["mid"] == 1
    with pytest.raises(ValueError):
        signals(prices, ("甲",), date(2018, 6, 1), date(2018, 7, 14))


def test_duplicate_wide_clock_must_agree():
    def view(q):
        w = {
            "origin": "2019-01-12",
            "reference_month": "2018-11",
            "issued_on": "2019-01-12",
            "target_month": "2019-07",
            "cities": {"甲": {"forecast_pct": dict.fromkeys("UFAQ", q)}},
        }
        return {k: {"windows": [w]} for k in ("initial", "revision")}

    with pytest.raises(ValueError):
        reconcile(view(2), view(1))


def test_actual_turns_are_adjacent_not_across_ties():
    rows = []
    for i, y in enumerate((-1, 1, 0, -1, 1, -1), 1):
        cell = {
            "observed_sign": y,
            "observed_pct": y,
            "forecast_pct": {"B": 1, "Q": -2, "T": 1},
            "forecast_sign": {"B": 1, "Q": -1, "T": 1},
        }
        rows.append({"origin": f"2014-0{i}-12", "cities": {"甲": cell}})
    diag = diagnostics(rows)
    assert diag["turn_up"]["net"] == 2 and diag["turn_down"]["net"] == -1
    assert diag["down_2014"]["n"] == 6
