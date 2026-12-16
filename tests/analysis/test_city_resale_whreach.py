from datetime import date

from scripts.analysis.city_resale_whreach import (
    district_change,
    first,
    reconstruction,
    shift,
)


def test_reconstruction_is_conditional_on_area_and_scope():
    r = {"sales": {"area_10k_m2": "1.00"}, "shares": ["25.00"] * 4, "scope": "网签"}
    q = {"values": {"A": (100, 1000000)}, "total": 1000000}
    assert reconstruction(r, q)["range"] == [50, 50]
    assert reconstruction({**r, "scope": "含预签约"}, q)["range"] is None
    assert reconstruction(r, {**q, "total": 1005001})["range"] is None
    assert not reconstruction(r, {**q, "values": {"A": (99, 1000000)}})["solutions"]


def test_same_district_must_satisfy_both_criteria():
    old = {
        "values": {"A": (10, 100), "B": (10, 100), "C": (10, 100)},
        "days": 30,
        "total": 300,
    }
    new = {
        "values": {"A": (11, 99), "B": (13, 140), "C": (9, 65)},
        "days": 30,
        "total": 304,
    }
    result = district_change(old, new)
    assert result["small"] == 1 and result["flags"] == "BD"
    assert shift(10, 100, 10, 99) == 0
    assert shift(10, 100, 10, 98) == -1
    assert shift(0, 0, 10, 90) == 0
    new["days"] = 33
    assert district_change(old, new)["flags"] == ""


def test_late_and_quarantined_month_cannot_be_substituted():
    day = date(2023, 4, 12)
    book = {
        date(2023, i, 1): {
            "by": day if i == 3 else date(2023, 3, 7),
            "state": "ok",
            "scope": 1,
            "values": {"A": (i, 100)},
            "total": 100,
            "days": 31,
        }
        for i in range(1, 4)
    }
    seen = set()
    assert first(book, day.replace(day=1), day, seen)["month"] == "2023-02"
    assert first(book, day.replace(day=1), day, seen)["source"] == "repeat"
    book[date(2023, 3, 1)]["state"] = "quarantine"
    assert (
        first(book, day.replace(day=1), day.replace(day=13), set())["source"]
        == "excluded"
    )
