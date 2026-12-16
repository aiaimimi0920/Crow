"""Boundary checks for the one-print policy confirmation."""

from datetime import date

import pytest

from scripts.analysis.city_resale_quotaprint import decide, merge, signal


def test_confirmations_are_strict_and_do_not_replace_bearish_calls():
    assert decide(True, True, 0, -1, -1, 999) == "BCD"
    assert decide(True, True, 0, 1, 0, 1000) == "C"
    assert decide(True, True, 1, 0, -1, 1001) == "PC"
    assert decide(True, True, -2, -1, -2, 999) == "PBC"
    assert decide(False, True, 1, -1, -2, 999) == ""
    assert decide(True, False, 1, -1, -2, 999) == ""


def test_duplicates_fail_closed():
    r = {"sign": -1, "ready": "2020-07-27"}
    with pytest.raises(ValueError, match="two actions"):
        merge({"city": [r, r]}, {}, {})
    with pytest.raises(ValueError, match="unmatched"):
        merge({}, {"events": {}, "incomplete": {}}, {"city": {}})


def test_same_day_is_excluded_from_pre_news_price_year():
    cal = {}
    own, peers = {}, {}
    for i in range(1, 16):
        m = date(2019 + (i - 1) // 12, (i - 1) % 12 + 1, 1)
        day = m.replace(day=15)
        tick = 900 if i == 13 else 1001
        cal[m] = (day, {"city": tick})
        own[m] = {"public_by_day": str(day), "ticks": {"city": [tick]}}
        peers[m] = {"public_by_day": str(day), "ticks": {j: [1000] for j in range(16)}}
    v = signal(
        "city",
        "2020-01-15",
        "later",
        date(2020, 2, 1),
        date(2020, 3, 12),
        cal,
        own,
        peers,
        1,
    )
    assert v["last"] == "2019-12" and v["hot"]
