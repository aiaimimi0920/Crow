from fractions import Fraction

import pytest

from scripts.analysis import city_resale_demandclock as model


def test_scale_and_touching_bounds():
    lo, hi = model.bounds("-0.02%")
    assert lo == Fraction(99975, 100000) and hi == Fraction(99985, 100000)
    assert model.compare(model.bounds("-1%"), model.bounds("-2%")) == 0
    with pytest.raises(ValueError, match="nonpositive"):
        model.bounds("-100%")


def test_stock_depletion_need_not_mean_more_sales():
    row = ["90", "-10%", "1%", "12.0", "-3%", "-7%"]
    a, v = model.decision(model.snapshot(row), [5, 3], 1001)
    assert a["C"] and a["Y"] and not a["B"] and v["speed"] == -1
    row[1] = "-1%"
    a, v = model.decision(model.snapshot(row), [5, 3], 1000)
    assert a["H"] and not a["B"] and v["speed"] == 1
    assert model.decision(model.snapshot(row), [5, 3], 1001)[0]["B"]


def test_adjacent_editions_same_vendor_only():
    def table(stock, source):
        row = model.snapshot([stock, "-10%", "1%", "12.0", "-3%", "-7%"])
        return {"vendor": source, "cities": {"甲": row}}

    rec = model.consistency(
        {
            "2024-12": table("100", "x"),
            "2025-01": table("90", "x"),
            "2025-02": table("90", "y"),
            "2025-04": table("90", "y"),
        }
    )
    assert rec == {
        "stock": [["2025-01", "甲", True]],
        "duration": [["2025-01", "甲", False]],
    }


def test_blind_attenuation_same_budget():
    assert model.attenuation([(False, 4), (True, -1), (True, 0)]) == [3, 2, -1, 2]
    assert model.attenuation([(False, 4)]) is None
