from datetime import date

import pytest

from scripts.analysis.city_resale_qshadow import (
    read,
    risk,
    settlement,
    shadow,
    strategy,
    verify,
)


def test_exact_risk_and_amendment_boundaries():
    assert not risk(-0.3, None)
    assert risk(-0.2999, None)
    assert risk(1, [1, 1, 1])
    assert not risk(1, [2, 1, 1])
    signals = {"S": -1, "W": -1, "C": -1}
    f = {"U": 1, "Q": -0.5}
    verify(f, False, 1, signals, date(2013, 6, 1))
    verify(f, True, -1, signals, date(2013, 5, 1))
    with pytest.raises(ValueError, match="unmatched Q"):
        verify(f, False, 1, signals, date(2013, 5, 1))


def test_scenarios_need_same_direction_and_strict_smallness():
    assert not shadow([1002, 1000, 1003], [3, 3, 3], 1, False)
    assert shadow([1002, 1000, 1002], [3, 3, 3], 1, False)
    assert not shadow([1002, 1000, 1002], [3, 3, 3], 1, True)
    assert not shadow([1002, 1000, 1000], [3, 3, 3], 1, False)


def test_net_vote_and_falling_breadth_are_different():
    f = {"J": 1, "N": 2, "U": 1}
    tick = [1002, 1000, 1001]
    calls = strategy(f, tick, [3, 3, 1], True, 1, 4)
    assert calls["B"] == 1 and calls["P"] == -0.5
    assert strategy(f, tick, [3, 3, 1], True, -1, 0)["B"] == -0.5
    assert strategy(f, tick, None, True, -1, 0)["B"] == 1


def test_missing_member_masks_group_and_late_basket_fails():
    days = [date(2020, i, 1) for i in (1, 2, 3)]
    m = days[-1]
    day = "2020-04-16"
    cal = {t: {"public_by_day": day, "ticks": {"a": [1001], "b": [999]}} for t in days}
    bands = {t: {"a": [1001] * 3, "b": [999] * 3} for t in days}
    bands[days[0]]["b"][1] = None
    peer = {m: {"public_by_day": day, "ticks": {"c": [999]}}}
    assert read(cal, peer, bands, m, day, ["ab"]) == (-1, {"a": None, "b": None})
    peer[m]["public_by_day"] = "2020-04-17"
    with pytest.raises(ValueError, match="unpublished"):
        read(cal, peer, bands, m, day, ["ab"])


def test_next_month_diagnostic_does_not_require_price_turn():
    c = {"forecast_sign": {"J": 1}, "high": False, "net": -1}
    later = {"forecast_sign": {"N": -1}, "high": True, "quarter": 1, "layer": "Q"}
    assert settlement(c, later) == "risk_opposed_low"
    assert settlement(c, {**later, "quarter": -1}) == "other"
    assert settlement(c, None) == "missing"
