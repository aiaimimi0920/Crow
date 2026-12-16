from datetime import date
from itertools import product

import pytest

from scripts.analysis.city_resale_balancecycle import attribution, cycle, path
from src.analysis.six_month.contracts import add_months


def test_common_acceleration_requires_all_three_and_keeps_old_control():
    for loan, deposit, rate in product((-1, 0, 1), repeat=3):
        ev = {"votes": {"Y": loan, "H": rate, "B": 1}}
        v = cycle(ev, deposit)["votes"]
        assert v["C"] == 1
        assert v["B"] == (loan if rate == loan == deposit else 0)
        if v["B"]:
            assert v["P"] == v["H"] == v["B"]


def test_integer_path_splits_future_not_reference_months():
    t = date(2021, 5, 1)
    cal = {
        add_months(t, i): {"ticks": {"k": [tick]}}
        for i, tick in enumerate([1200, 999, 1000, 1000, 1001, 1000, 1000])
    }
    assert path(cal, "k", "2021-05-12", -1) == (-1, 1)
    with pytest.raises(ValueError, match="target"):
        path(cal, "k", "2021-05-12", 1)


def test_disjoint_excludes_both_five_month_overlaps():
    starts = ("2020-11", "2020-12", "2021-11", "2021-12")
    rows = []
    cal = {}
    for month in starts:
        t = date.fromisoformat(month + "-01")
        for i in range(1, 7):
            cal[add_months(t, i)] = {"ticks": {"k": [1001]}}
        cell = {
            "forecast_sign": {"B": -1, "A": 1},
            "forecast_pct": {"B": -0.5, "A": 1.0},
            "observed_sign": 1,
            "observed_pct": 1.0,
        }
        rows.append({"origin": month + "-12", "cities": {"k": cell}})
    stats = attribution(rows, {"k": cal})
    assert stats["disjoint"] == {"n": 2, "net": -2, "mae_delta_pp": 1.5}
    assert stats["paths"]["down"]["first_oppose"] == 4
