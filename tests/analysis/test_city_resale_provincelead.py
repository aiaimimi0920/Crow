"""No mixed credit clocks, false precision or city-weighted placebo."""

from datetime import date

import pytest

from scripts.analysis.city_resale_provinceflow import trend
from scripts.analysis.city_resale_provincelead import compare, decide, slowing, timing
from src.analysis.six_month.contracts import add_months


def test_price_comparisons_require_latest_pair_and_product():
    assert slowing([1000, 998, 998], [1000] * 3)
    assert not slowing([998, 998, 999], [1000] * 3)
    assert not slowing([1020, 995, 995], [1000] * 3)
    assert not slowing([999] * 3, [1000] * 3)


def test_early_credit_missing_excludes_all_arms():
    m = date(2019, 12, 1)
    at = "2020-02-12"
    data = {
        add_months(m, -i): {
            "status": "ok",
            "scope": "all",
            "available": "2020-02-01",
            "household": 500 - i * i,
            "total": 5000,
        }
        for i in range(22)
    }
    info = {**trend(data, m, at), "month": "2019-12"}
    assert compare(data, info, at) == [True, True, True]
    data[add_months(m, -21)]["available"] = at
    assert compare(data, info, at) is None


def test_price_only_not_counted_as_joint():
    p = decide(2, [True, True, False], True)
    assert p["P"] == p["H"] == 2 and p["L"] == p["C"] == -1
    p = decide(2, [False, False, True], True)
    assert p["P"] == p["X"] == -1 and p["D"] == 2 and p["H"] == 1


def test_placebo_one_cell_per_report_across_cities_and_reuse():
    def row(t, m, k, y, on):
        return {
            "origin": t,
            "month": m,
            "city": k,
            "truth": y,
            "credit": [False, False, on],
            "cool": True,
        }

    batch = [
        row("2019-12", "2019-11", "武汉", -1, True),
        row("2020-01", "2019-11", "宜昌", -1, True),
        row("2019-10", "2019-09", "宜昌", 1, False),
    ]
    assert timing(batch) == {
        "reports": 2,
        "selected": 1,
        "mixed": 1,
        "actual": 2,
        "expected": 0.5,
        "excess": 1.5,
    }
    with pytest.raises(ValueError):
        timing(batch + [row("2020-01", "2019-11", "武汉", 1, False)])
