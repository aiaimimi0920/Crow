"""Check the registered clock, asymmetric volume boundary and lag policy."""

from scripts.analysis.city_resale_squeeze import apply, calendar, opposite
from scripts.analysis.city_resale_squeeze_source import extract, time_bound


def test_extremes_are_multiplicative_and_must_be_confirmed():
    assert opposite((-500, -1), 1)
    assert not opposite((-499, -1), 1)
    assert not opposite((-500, 0), 1)
    assert not opposite((999, None), -1)
    assert opposite((1000, None), -1)
    assert not opposite((1010, -1), -1)


def test_lag_and_alternate_do_not_fill_missing_month():
    v = (-510, None)
    ticks = [1010] * 6 + [1001] * 6
    p = apply(2, ticks, None, v, v)
    assert p["P"] == p["S"] == -1 and p["B"] == p["A"] == 2
    assert apply(2, ticks, v, None, None)["B"] == -1
    assert apply(2, ticks[::-1], v, None, None)["B"] == 2
    assert apply(-2, [990] * 6 + [999] * 6, (1000, 1), None, None)["B"] == 1


def test_missing_week_cannot_be_a_shock():
    z = calendar({}, {"2018-03": {"rows": {"北京": [1, 2, -50, 0, 1, 2, -50]}}}, {})
    assert z["2018-03"]["sw"] == {}


def test_different_week_ends_and_naive_time():
    s = "二手房本周成交情况（2018/3/24—2018/3/30）二手房累计成交情况（截至2018/3/23）"
    assert extract(s, "2018-04-02")["status"] == "mismatch"
    assert time_bound("D:20180411100000") == "2018-04-12"
    assert time_bound("D:20180411100000+08'00'") == "2018-04-11"
