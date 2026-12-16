from datetime import date

import pytest

from scripts.analysis.city_resale_qlocal import ceiling, flags, select, shared


def test_worst_case_rounding_and_observations():
    assert flags([1, 0, -2])["B"]
    assert not flags([0, 0, -2])["B"]
    assert not flags([2, 3, -1])["B"]
    assert flags([-1, 0, 2])["P"]


def test_one_report_cannot_pick_only_the_winning_issue():
    r = ("2013-10", "2013-11")
    rows = [
        ("2013-12", r, "A", -1, False),
        ("2013-12", r, "B", -1, True),
        ("2014-01", r, "A", 1, True),
    ]
    a = ceiling(rows)
    assert (a["by_month"], a["by_report"], a["by_city_month"]) == (1, 0, 1)
    assert a["selection_gain"] == 0
    b = shared(rows)
    assert b["opposite_results"] == 1 and b["report_city_bound"] == 0
    assert ceiling([])["realized"] == 0


def test_hindsight_not_used_to_pick_cities():
    pair = ("a", "b")
    r = ceiling([("m", pair, str(i), v, i == 0) for i, v in enumerate([1, -1, -1])])
    assert r["expected"] == pytest.approx(-1 / 3)
    assert r["realized"] == 1 and r["by_month"] == 0


def test_negative_direction_uses_relative_strength_and_ignores_labels():
    def series(k, values):
        return {
            date(2021, m, 1): {"ticks": {k: [v]}, "public_by_day": "2021-04-12"}
            for m, v in enumerate(values, 1)
        }

    c = {
        "forecast_pct": {"N": -1, "J": -1, "U": -1, "E": 0.5},
        "forecast_sign": {"J": -1},
    }
    w = {"reference_month": "2021-03", "issued_on": "2021-04-12", "cities": {"X": c}}
    base, peer = series("X", [995, 996, 999]), series("Y", [996] * 3)
    assert select(w, base, peer)["cities"]["X"]["forecast_pct"]["B"] == 0.5
    with pytest.raises(ValueError, match="overlap"):
        select(w, base, base)
    with pytest.raises(ValueError, match="unreleased"):
        select({**w, "issued_on": "2021-04-11"}, base, peer)
