from datetime import date

import pytest

from scripts.analysis.city_pmi_local import calls, label_bounds, local, ratio_side
from src.analysis.six_month.contracts import add_months


def fixture():
    cal = {}
    for i in range(-16, 7):
        m = add_months(date(2022, 6, 1), i)
        cal[m] = {
            "ticks": {"A": [1000, 1000, 1010]},
            "public_by_day": str(add_months(m, 1).replace(day=15)),
            "base": 2020,
        }
    return cal


def test_strict_separation():
    assert ratio_side([1001], [1000]) == 0
    assert ratio_side([998], [1000]) == -1
    assert ratio_side([1001] * 3, [1000] * 3) == 0
    assert ratio_side([1001, 1002, 1001], [1000] * 3) == 1
    with pytest.raises(ValueError):
        ratio_side([1000], [])


def test_late_reports_and_fixed_origin():
    cal = fixture()
    m = date(2022, 6, 1)
    cal[m]["ticks"]["A"] = [1004, 999, 1010]
    with pytest.raises(ValueError, match="unpublished"):
        local(cal, m, "A", "2022-07-14")
    info = local(cal, m, "A", "2022-07-15")
    assert info == {
        "annual": [1000, 999],
        "slope": 0,
        "quarter": 1,
        "level": -1,
        "relative": 1,
    }
    cal[date(2022, 7, 1)]["ticks"]["A"] = [900, 900, 900]
    assert local(cal, m, "A", "2022-07-15") == info


def test_support_opposition_and_missing():
    info = {"slope": 0, "relative": 1, "level": -1, "quarter": 1}
    x = calls(2, info, -1, 0)
    assert x["B"] == x["C"] == x["D"] == -1
    assert x["H"] == x["strictB"] == x["S"] == 2
    info["slope"] = -1
    y = calls(2, info, 1, 1)
    assert y["B"] == y["H"] == y["strictH"] == y["L"] == -1
    assert y["J"] == 2
    z = calls(-2, info, 1, 1)
    assert z["B"] == z["H"] == -2 and z["C"] == 1
    assert calls(2, info, 0, 0)["L"] == -1
    assert set(calls(2, None, -1, -1).values()) == {2}


def test_label_does_not_bridge_base_years_or_rewrite_conflict():
    cal = fixture()
    t = "2022-06-12"
    assert label_bounds(cal, t, "A")["status"] == "uncertain"
    end = cal[date(2022, 12, 1)]
    end["ticks"]["A"][2] = 1012
    assert label_bounds(cal, t, "A")["status"] == "up"
    end["base"] = 2015
    assert "fixed" not in label_bounds(cal, t, "A")["pieces"]
    end["ticks"]["A"][1] = 1030
    result = label_bounds(cal, t, "A")
    assert result["status"] == "conflict" and result["intersection"] is None
