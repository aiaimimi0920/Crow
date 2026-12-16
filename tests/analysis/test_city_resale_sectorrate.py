from datetime import date

from scripts.analysis.city_resale_sectorrate import mask, rates, stress


def test_no_fallback_on_missing_previous():
    cal = {
        date(2020, i * 3, 1): {
            "quarter": "2020Q" + str(i),
            "strict": f"2020-{3 * i + 1:02d}-25",
            "bp": bp,
        }
        for i, bp in enumerate((504, 501, 505), 1)
    }
    t = "2020-11-12"
    assert rates(cal, t, t) == {
        "quarters": ["2020Q1", "2020Q2", "2020Q3"],
        "by": "2020-10-25",
        "diff": [-3, 4],
    }
    cal[date(2020, 3, 1)]["strict"] = t
    assert rates(cal, t, t) is None
    del cal[date(2020, 6, 1)]
    assert rates(cal, t, t) is None


def test_trigger_and_no_data():
    assert mask(True, None) == "D"
    assert mask(True, {"diff": [-2, 1]}) == "D"
    assert mask(True, {"diff": [1, 2]}) == "PBCD"
    assert mask(True, {"diff": [2, 2]}) == "BD"
    assert mask(False, {"diff": [-1, 2]}) == "C"


def test_shared_rate_exposure():
    times = {
        "a": {"rate": {"quarters": ["1", "2", "3"]}},
        "b": {"rate": {"quarters": ["3", "4", "5"]}},
    }
    q = {"alerts": {"a": [2, 2], "b": [1, 1]}, "timing": {"P": {"net": 3}}}
    x = stress(times, q)
    assert x["drop"] == 0 and x["distinct"] == 2 and x["by_report"]["3"] == 3
