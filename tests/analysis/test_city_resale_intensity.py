from datetime import date

import pytest

from scripts.analysis.city_resale_intensity import movements, strength


def test_new_supporters_do_not_count_as_continuers():
    moves = {"a": (1001, 1003), "b": (1001, 1002), "c": (999, 1003), "d": (1000, 1001)}
    accept, detail = strength(moves, "a", 1, (3, 2, 3, 1, 3))
    assert detail == [True, 1, 1, 3, True]
    assert accept["C"] and accept["L"] and accept["F"] and not accept["B"]


def test_downward_changes_and_majority_are_independent():
    moves = {"a": (1001, 999), "b": (999, 998), "c": (999, 997), "d": (1001, 1001)}
    accept, _ = strength(moves, "a", -1, (3, 2, 2, 2, 2))
    assert accept["B"] and not accept["L"]
    accept, _ = strength(moves, "a", -1, (3, 1, 2, 1, 2))
    assert accept["A"] and not accept["B"]


def test_new_month_must_have_been_published():
    cal = {
        date(2019, m, 1): {
            "ticks": {"a": [1000 + m]},
            "public_by_day": f"2019-0{m + 1}-15",
        }
        for m in (1, 2)
    }
    w = {"issued_on": "2019-03-12", "reference_month": "2019-02"}
    with pytest.raises(ValueError, match="unpublished"):
        movements(cal, w, ["a"])
