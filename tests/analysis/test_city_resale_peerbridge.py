from datetime import date

import pytest

from scripts.analysis.city_resale_peerbridge import match, outcomes, overlap
from src.analysis.six_month.contracts import add_months


def test_bridge_and_short_are_not_the_scored_quarters():
    m = date(2020, 12, 1)
    cal = {
        add_months(m, i): {"ticks": {"k": [tick]}}
        for i, tick in enumerate([990, 1010, 1010, 999, 999, 999, 1000, 1000, 1000])
    }
    assert outcomes(cal, "k", "2020-12", "2021-02-12", 1, -1) == [1, 1, 0, 0, 0]
    with pytest.raises(ValueError, match="six-month"):
        outcomes(cal, "k", "2020-12", "2021-02-12", 1, 1)
    with pytest.raises(ValueError, match="gap"):
        outcomes(cal, "k", "2020-12", "2021-03-12", 1, 1)


def test_same_side_margin_and_reused_controls():
    hit, miss = [1] * 5, [0] * 5
    near = [
        ["2021-01", "a", 1, 999, hit],
        ["2021-01", "b", 1, 998, miss],
        ["2020-02", "b", 1, 998, hit],
    ]
    controls = {
        ("2021-01", 1): [("x", 997, hit), ("y", 998, miss)],
        ("2021-01", -1): [("z", 999, hit)],
    }
    one = match(near, controls, 1)
    assert one["n"] == one["unique_controls"] == 2
    assert one["phases"]["full"]["expected"] == 0.5
    assert one["phases"]["first"]["without_2021"] == 0
    assert match(near, controls, 0)["n"] == 1
    assert match(near, {}, None)["phases"]["bridge"] is None


def test_common_price_uses_earliest_issue_not_named_initial():
    a = ["2021-02-12", "k", 1, 998, [1, 1, 0, 0, 0], "2020-12", "2021-02-12"]
    b = ["2021-01-12", "k", 1, 998, [0, 1, 1, 0, 1], "2020-12", "2021-01-15"]
    assert overlap([a], [b])["first_hits"]["full"] == 1
    with pytest.raises(ValueError, match="repeated"):
        overlap([a, a], [b])
    b[4][1] = 0
    with pytest.raises(ValueError, match="inconsistent"):
        overlap([a], [b])
