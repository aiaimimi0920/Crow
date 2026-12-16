from datetime import date

import pytest

from scripts.analysis.city_resale_agepool import adjust, select, settle, state


def test_six_month_spacing_is_greedy_from_latest_and_not_row_count():
    rows = [
        ("2020-01-12", 2),
        ("2020-06-12", -80),
        ("2020-07-12", 1),
        ("2021-01-12", 3),
    ]
    assert select(rows) == {
        "value": 2,
        "rows": [list(r) for r in rows[::-1] if r[1] != -80],
    }
    assert select(rows[1:])["value"] is None


def test_no_target_in_latest_reference_or_released_on_issue_day():
    cal = {
        date(2020, i, 1): (date(2020, i + 1, 16), {"a": 1000, "b": 1000, "c": 1001})
        for i in range(2, 8)
    }
    args = ("2020-01-12", {"tag": ["a", "b", "c"]})
    for ref, issued in (("2020-07", "2020-09-12"), ("2020-08", "2020-08-16")):
        with pytest.raises(ValueError, match="unsettled"):
            settle(*args, ref, issued, cal)
    assert settle(*args, "2020-08", "2020-09-12", cal) == {"tag": 0}


def test_no_false_majority_or_direction_loss():
    assert state(-1, 1, {-1: 8}, 16) == "down_turn_other"
    assert state(-1, 0, {-1: 9}, 16) is None
    assert adjust(-1, 2) == {"P": 0.5, "B": -0.5, "C": 0.5, "D": -0.5}
    assert adjust(-1, -3) == {"P": -1, "B": -2, "C": -2, "D": -1}
    assert adjust(1, 0) == {"P": 1, "B": 0.5, "C": 0.5, "D": 0.5}
    assert adjust(0, 3) == dict.fromkeys("PBCD", 0)
