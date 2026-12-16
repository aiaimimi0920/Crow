"""Thresholds are calendar based; zero is not a new direction."""

from datetime import date

import pytest

from scripts.analysis.city_resale_chainbias import offset, predict, settle, state


def test_six_distinct_months_required():
    row = {(1, 0, 1): -4, (1,): 2}
    assert offset([row] * 35, (1, 0, 1)) is None
    assert offset([row] * 5 + [{}] * 31, (1, 0, 1)) is None
    fix = offset([row] * 6 + [{}] * 30, (1, 0, 1))
    assert predict(1, fix) == {"A": 1, "P": -1, "B": -1, "C": 1, "D": 2}
    assert predict(2, fix)["P"] == 2
    assert predict(-1, fix)["D"] == -1
    assert predict(0, None) == dict.fromkeys("APBCD", 0)
    assert state(1, None) is None


def test_current_and_same_day_training_labels_rejected():
    w = {"origin": "2020-01-12"}
    cal = {date(2020, i, 1): (date(2020, i + 1, 12), {}) for i in range(2, 8)}
    for m, at in [(7, 13), (8, 12)]:
        with pytest.raises(ValueError, match="premature"):
            settle(w, {}, set(), cal, date(2020, m, 1), date(2020, 8, at))
