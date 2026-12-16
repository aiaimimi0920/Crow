from datetime import date
from itertools import product

import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.city_two_markets import diagnostics, project, resolve
from src.analysis.six_month.contracts import HOLDOUT_CITIES


@pytest.mark.parametrize("side", [-1, 1])
def test_only_concordant_votes_can_override_the_market_baseline(side):
    for risk, x, r in product((False, True), (-1, 0, 1), (-1, 0, 1)):
        u = -2 * side
        a = side if risk else u
        pct = {"U": u, "A": a, "F": a, "Q": a}
        out = resolve(pct, side, x, [x - r] * 16)["forecast_pct"]
        assert out["B"] == (side if x == r == side else u if x == r == -side else a)
        assert out["P"] == out["B"]
        assert out["M"] == side
        assert out["X"] == (a if not x else side if x == side else u)
        assert out["R"] == (a if not r else side if r == side else u)


def test_relative_ties_and_non_conflicts_do_not_change_direction():
    old = dict.fromkeys("UFAQ", 2)
    x = resolve(old, -1, -1, [-2] * 7 + [0] * 7 + [-1] * 2)
    assert x["relative_net"] == 0 and x["forecast_pct"]["B"] == 2
    with pytest.raises(ValueError, match="partial"):
        resolve(old, -1, -1, [0] * 15)
    old["Q"] = -1
    x = resolve(old, 1, -1, [0] * 16)
    assert x["forecast_pct"]["P"] == -1 and x["forecast_pct"]["B"] == 2
    with pytest.raises(ValueError, match="financial"):
        resolve(old, -1, -1, [0] * 16)
    assert not any(
        resolve(dict.fromkeys("UFAQ", 0), -1, -1, [0] * 16)["forecast_pct"].values()
    )


def example(city="武汉"):
    m = date(2021, 6, 1)
    day = date(2021, 7, 15)
    ref = {m: (day, dict.fromkeys(BASKET, 101))}
    new = {
        date(2021, j, 1): (day, {**dict.fromkeys(BASKET, 100), city: 101})
        for j in (4, 5, 6)
    }
    before = {
        "origin": "2021-08-12",
        "issued_on": "2021-08-12",
        "target_month": "2022-02",
        "reference_month": "2021-06",
        "basket": {"available_on": str(day), "up": 16, "down": 0, "flat": 0},
        "cities": {
            city: {"forecast_pct": dict.fromkeys("UFAQ", -2), "high_risk": False}
        },
    }
    return ref, new, "initial", before, before


def test_issue_day_and_missing_month_do_not_use_bridge_or_target():
    args = example()
    out = project(*args)
    assert out["cities"]["武汉"]["forecast_pct"]["B"] == 1
    args[1][date(2021, 7, 1)] = (date(2021, 8, 11), {})
    assert project(*args) == out
    key = date(2021, 5, 1)
    args[1][key] = (date(2021, 8, 13), args[1][key][1])
    assert project(*args)["cities"]["武汉"]["forecast_pct"]["B"] == -2
    del args[1][key]
    assert project(*args)["available_on"] is None
    with pytest.raises(ValueError, match="panel"):
        project(*example(next(iter(HOLDOUT_CITIES))))
    args[3]["reference_month"] = "2021-07"
    with pytest.raises(ValueError, match="clock"):
        project(*args)


def test_direction_attribution_separates_reinstatement_and_extra_flip():
    row = project(*example())
    cell = row["cities"]["武汉"]
    cell.update(observed_sign=1, observed_pct=1)
    other = resolve({"U": -2, "A": 1, "F": 1, "Q": 1}, 1, -1, [0] * 16)
    other.update(observed_sign=1, observed_pct=1)
    row["cities"]["温州"] = other
    d = diagnostics([row])
    assert d["extra"]["1"]["gained"] == 1
    assert d["restore"]["-1"]["lost"] == 1
    assert d["changed"]["net"] == 0
