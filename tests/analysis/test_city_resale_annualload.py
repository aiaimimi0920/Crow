import pytest

from scripts.analysis.city_resale_annualload import (
    actions,
    annual,
    assignments,
    summarize,
)


def test_age_13_same_day_and_stale_release():
    rows = {
        "2018-12": {"public_by_day": "2019-01-21", "gap": 2},
        "2019-11": {"public_by_day": "2019-12-13", "gap": -4},
        "2019-12": {"public_by_day": "2020-01-17", "gap": 1},
    }
    q = annual(rows, "2020-01-12", "2020-01-17")
    assert q == {"report": "2018-12", "age": 13, "positive": True}
    assert actions(q, False) == "PBD"
    q = annual(rows, "2020-01-12", "2020-01-18")
    assert actions(q, False) == "B"
    with pytest.raises(ValueError, match="different annual"):
        actions(q, True)
    assert annual(rows, "2021-02-12", "2021-02-12") is None


def test_annual_rollover_and_half_year_split():
    rows = {"2019-12": {"public_by_day": "2020-01-17", "gap": 100}}
    assert annual(rows, "2020-01-12", "2020-01-12") is None
    assert actions(annual(rows, "2020-06-12", "2020-06-12"), True) == "PABC"
    assert actions(annual(rows, "2020-07-12", "2020-07-12"), True) == "PABD"


def test_preserve_shared_assignments_not_best_year_per_group():
    def window(y, up):
        return {
            "annual": {"report": str(y - 1) + "-12", "positive": up},
            "origin": f"{y}-03-12",
            "cities": {
                "x": {"broad_stall": True, "observed_sign": -1 if up else 1},
                "y": {"broad_stall": True, "observed_sign": 1 if up else -1},
            },
        }

    seq = [window(2019, True), window(2019, True), window(2020, False)]
    z = assignments(seq, {"first": ["x"], "second": ["y"]})
    assert z["reference"]["first"] == [2, 2, 0]
    assert z["counts"] == {
        "total": 2,
        "first": 1,
        "second": 2,
        "together": 1,
        "robust": 0,
    }


def test_drop_origin_years_not_report_years():
    data = [("a", "2018", False, 1), ("a", "2019", True, 3), ("b", "2020", True, 2)]
    assert summarize(data, ["a", "b"]) == [6, 5, 1]
