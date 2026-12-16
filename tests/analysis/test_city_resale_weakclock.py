from datetime import date

import pytest

from scripts.analysis.city_resale_weakclock import predict, price_flags, prices


def test_new_and_old_windows_can_disagree_both_ways():
    f = price_flags([990, 990, 990, 1010, 1010])
    assert f["F"] and f["S"] and f["Z"] and not f["T"]
    t = price_flags([1010, 1010, 1010, 990, 990])
    assert t["T"] and not any(t[k] for k in "FSDPZL")


def test_touching_bounds_are_not_improvement():
    f = price_flags([990, 990, 990, 991, 991])
    assert f["F"] and f["T"] and f["P"] and not f["S"] and not f["D"]
    assert price_flags([990, 990, 990, 988, 988])["D"]
    assert price_flags([990, 990, 990, 992, 992])["S"]


def test_credit_is_not_vetoed_by_price():
    flags = price_flags([1010] * 5)
    assert set(predict(-2, True, False, True, flags).values()) == {1}
    assert set(predict(-2, True, True, False, flags).values()) == {-2}
    assert set(predict(-2, False, True, True, flags).values()) == {-2}
    assert set(predict(2, True, True, True, flags).values()) == {2}


def test_clock_never_uses_last_month_and_rejects_late_reports():
    cal = {
        date(2024, m, 1): {"public_by_day": "2024-09-11", "ticks": {"北京": [990 + m]}}
        for m in range(3, 8)
    }
    assert prices(cal, "北京", "2024-09-12") == [993, 994, 995, 996, 997]
    cal[date(2024, 3, 1)]["public_by_day"] = "2024-09-12"
    with pytest.raises(ValueError, match="not frozen"):
        prices(cal, "北京", "2024-09-12")


def test_full_five_month_window_required():
    with pytest.raises(ValueError, match="t-6"):
        price_flags([999] * 4)
