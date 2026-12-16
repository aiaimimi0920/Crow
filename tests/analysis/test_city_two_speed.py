from datetime import date

import pytest

from scripts.analysis.run_city_two_speed import decide, month, ranks, rule, summarize


def test_disjoint_legs_and_frozen_direction():
    f = dict.fromkeys("UQTDZB", -2)

    def call(first, last):
        v = decide(f, [first] * 9 + [last] * 3)["forecast_pct"]
        return [v[k] for k in "BMNX"]

    assert call(101, 101) == [1, 1, 1, -2]
    assert call(100, 101) == [-2, 1, 1, -2]
    assert call(101, 99) == [-2, -2, 1, -2]
    assert call(99, 101) == [-2, 1, -2, -2]
    assert call(100, 100) == [-2] * 4
    f["Z"] = -3
    assert call(101, 101) == [-2] * 4
    with pytest.raises(ValueError, match="incomplete"):
        decide(f, [101] * 11)


def test_late_month_rejected():
    cal = {date(2013, i, 1): (date(2014, 1, 15), {"武汉": 101.0}) for i in range(1, 13)}
    w = {
        "origin": "2014-02-12",
        "issued_on": "2014-02-12",
        "reference_month": "2013-12",
        "cities": {"武汉": {"forecast_pct": dict.fromkeys("UQTDZB", -2)}},
    }
    assert rule(cal, w, {})["武汉"]["forecast_pct"]["B"] == 1
    cal[date(2013, 2, 1)] = (date(2014, 2, 13), {"武汉": 99.0})
    with pytest.raises(ValueError, match="unavailable"):
        rule(cal, w, {})


def test_cutoff_ties_and_empty_month():
    assert ranks([2, 4, 4, 1]) == [-1, 2, 2, -3]
    cells = {
        str(i): {
            **decide(dict.fromkeys("UQTDZB", -2), [99] * 12),
            "observed_sign": 1 if i == 0 else -1,
        }
        for i in range(6)
    }
    w = {"cities": cells}
    a = month(w, ())
    zero = month(w, tuple(cells))
    assert zero["budget"] == 0
    assert summarize([a, zero])["ranks"]["mix"]["hits"] == pytest.approx(5 / 6)
    assert summarize([a, zero])["ranks"]["split"]["auc"] == 0.5
    assert month(w, ("0",))["missed"] == 0
