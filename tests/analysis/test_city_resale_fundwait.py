from datetime import date

import pytest

from scripts.analysis.city_resale_fundwait import decision, news, volume


def test_full_month_cutoff_and_cancellation():
    t = date(2021, 1, 12)
    events = [
        (date.fromisoformat(day), k, s, None, None)
        for day, k, s in (
            ("2020-10-25", "a", 0),
            ("2020-11-30", "b", -1),
            ("2020-12-01", "c", -1),
            ("2021-01-12", "d", 0),
        )
    ]
    assert news(events, t, t, "public") == {
        "ids": ["b"],
        "later": ["c"],
        "previous": True,
        "vote": -1,
    }
    assert news(events, t, t, "first")["vote"] == 0
    assert news(events, t, t, "delay")["ids"] == ["a"]
    assert news(events, t, t.replace(day=15), "public")["vote"] == 0
    with pytest.raises(ValueError, match="clock"):
        news(events, t, t.replace(day=11), "public")


def test_comparison_uses_frozen_prior_and_separates_gaps():
    t = date(2021, 1, 12)
    book = {
        "2021-01-12": {"units": [[200, 201], [300, 300]]},
        "2020-12-12": {"units": [None, [99, 100]]},
    }
    assert volume(book, t, 3) == (1, False)
    assert volume(book, t, 2) == (-1, False)
    book["2020-12-12"]["units"][1] = [100, 300]
    assert volume(book, t, 3) == (0, False)
    book["2020-12-12"]["units"][1] = None
    assert volume(book, t, 3) == (None, True)
    assert volume({}, date(2017, 1, 12), 3) == (None, False)
    assert decision(-1, 1, 1, -1) == "PCD"
    assert decision(-1, 1, None, 1) == "BC"
    assert decision(0, 0, 0, 0) == ""
