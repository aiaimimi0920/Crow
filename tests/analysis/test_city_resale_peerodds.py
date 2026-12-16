from datetime import date
from math import isclose

import pytest

from scripts.analysis.city_resale_peerodds import Fit, decide, settle, summarize
from src.analysis.six_month.contracts import add_months


def test_history_end_must_be_earlier_and_all_six_reports_public():
    t = date(2020, 1, 1)
    cal = {
        add_months(t, i): {"public_by_day": "2020-08-12", "ticks": {"a": [999]}}
        for i in range(1, 7)
    }
    start = ("2020-01-12", {"a": [1, 1], "withheld": [1, -1]}, {"a"})
    assert settle(cal, *start, date(2020, 8, 1), "2020-08-13") == [([1, 1], 1)]
    with pytest.raises(ValueError, match="unavailable"):
        settle(cal, *start, date(2020, 7, 1), "2020-08-13")
    cal[add_months(t, 2)]["public_by_day"] = "2020-08-13"
    with pytest.raises(ValueError, match="unavailable"):
        settle(cal, *start, date(2020, 8, 1), "2020-08-13")


def test_equal_month_weight_and_unpenalized_intercept():
    fit = Fit()
    x = [1] + [0] * 8
    for _ in range(35):
        fit.update([(x, 0)])
    fit.update([])
    assert fit.model() is None
    fit.update([(x, 1)] * 10)
    c = {"forecast_pct": {"A": 1, "N": 1, "D": 1, "B": -0.5}, "ticks": (1001, 999)}
    f, p = decide(c, fit.model(), x)
    assert all(isclose(v, 1 / 36) for v in p.values())
    assert f["B"] == 1 and f["R"] == -0.5
    assert decide(c, None, x)[1] is None


def test_risk_scores_are_paired_and_grouped_by_origin():
    def row(t, y, p):
        return [t, "x", None, None, y, {"C": 0.5, "B": p, "Y": p, "P": p, "H": p}]

    x = summarize([row("2021-01", 1, 1), row("2021-01", 0, 0), row("2020-02", 1, 0)])
    assert x["stats"]["B"]["right"] == 1
    assert x["stats"]["B"]["brier"] == 1 / 3
    assert x["without_2021"] == x["drop_best"] == -0.75
    assert summarize([]) is None
