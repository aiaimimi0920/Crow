"""Cross-province calibration cannot borrow from a current or excluded origin."""

from datetime import date

import pytest

from scripts.analysis.city_resale_bondresidual import gap, mature, shift, summarize


def test_equal_provinces_and_exclusions():
    seq = [("a", 1, 1, 1), ("a", 1, 1, 3), ("b", 1, 3, 6), ("c", -1, 1, 1)]
    assert gap(seq) == [3, 1, 2, 2.5]
    assert gap(seq, "b") == [1, 0, 1, 1]
    assert gap(seq, "c") is None
    assert gap(seq, h=-1) is None


def test_negative_spread_is_not_silently_discarded():
    month = {"a": [4, 8, -4, 0]}
    assert shift([month, {}, month], "a", 1) is None
    assert shift([month, {}, month, month], "a", -1) == {
        "n": 3,
        "local": 1,
        "overall": -1,
    }


def test_current_price_cannot_train():
    with pytest.raises(ValueError, match="unsettled"):
        mature(
            {"origin": "2024-01-12"}, {}, date(2024, 7, 1), date(2024, 8, 15), {}, []
        )
    assert summarize([None] * 6)["empty"] == 4000
