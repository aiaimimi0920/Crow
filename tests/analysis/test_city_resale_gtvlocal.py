"""No majority by plurality, no backdating and no hidden look-ahead."""

from datetime import date

import pytest

from scripts.analysis.city_resale_gtvlocal import leaders, majority, signs


def test_margin():
    assert signs([1001, 1000, 1000]) == (1, 0)
    assert signs([999, 1000, 1000]) == (-1, 0)
    assert signs([1001, 999, 1000]) == (-1, 0)
    assert signs([1001] * 3) == (1, 1)
    votes = {"a": (1, 1), "b": (1, 0), "c": (0, 0), "d": (-1, -1)}
    assert majority("abc", votes) == (1, 0)
    assert majority("abcd", votes) == (0, 0)
    assert majority("abx", votes) == (0, 0)


def test_quarter_and_bridge():
    g = {"other48": ["a"], "market16": ["b"]}
    w = {"cities": {"a": {}, "b": {}}, "issued_on": "2024-06-12"}
    cal = {
        date(2024, m, 1): (date(2024, m + 1, 16), {"a": 998, "b": 1002})
        for m in range(1, 6)
    }
    end, latest, future = list(cal)[2:]
    assert leaders(cal, w, g, end, latest) == {"a": (-1, True), "b": (1, True)}
    cal[latest][1]["a"] = 1010
    assert leaders(cal, w, g, end, latest) == {"b": (1, True)}
    assert not leaders(cal, w, g, future, latest)
    with pytest.raises(ValueError, match="unavailable price"):
        leaders(cal, w, g, end, future)
    del cal[end][1]["a"]
    assert not leaders(cal, w, g, end, latest)
