from datetime import date

import pytest

from scripts.analysis.city_resale_leadgap import lead, selection, signals


def test_strict_separation_accounts_for_both_sides_of_rounding():
    assert lead([1002] * 3, [1001] * 3, 1) == (True, False, True)
    assert lead([998] * 3, [999] * 3, -1) == (True, False, True)
    assert lead([998] * 3, [1000] * 3, -1) == (True, True, True)
    assert lead([999] * 3, [997] * 3, 1) == (False, True, False)


def test_update_cannot_rewrite_the_earlier_new_home_signal():
    def book(v):
        return {
            date(2020, i, 1): {
                "public_by_day": f"2020-0{i + 1}-15",
                "ticks": {"a": [v]},
            }
            for i in range(1, 5)
        }

    old = {"reference_month": "2020-03", "issued_on": "2020-05-12"}
    now = {"reference_month": "2020-04", "issued_on": "2020-05-15"}
    books = book(1000), book(1002)
    books[1][date(2020, 4, 1)]["ticks"]["a"] = [990]
    flags = signals(books, old, now, "a", 1)
    assert flags["B"] and not flags["L"]
    with pytest.raises(ValueError, match="unpublished"):
        signals(books, dict(old, issued_on="2020-04-14"), now, "a", 1)


def test_compare_with_same_month_same_direction_not_overall():
    def cell(y, keep):
        return {
            "flags": {"B": keep},
            "forecast_sign": {"N": 1, "D": -1},
            "observed_sign": y,
            "forecast_pct": {"N": 1, "D": -1},
            "observed_pct": y,
        }

    q = selection({"x": [cell(1, True), cell(-1, False)], "y": [cell(1, True)]})
    assert q == {"actual": 2, "expected": 1.0, "mixed": 1}
