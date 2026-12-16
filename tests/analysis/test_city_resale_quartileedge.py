from scripts.analysis.city_resale_quartileedge import actions, features, wave


def test_slowdown_despite_positive_quarter_with_mirror():
    for h in (-1, 1):
        ticks = [1000] * 3 + [1000 + h * n for n in (4, 4, 2)]
        v = features(ticks, h, True)
        signal = wave([v] * 4)
        assert actions(v, signal) == "PBCD"
        assert actions((3, 2, 4, 3), signal) == "BC"
        assert actions((1, 2, 4, 4), signal) == ""
        assert actions(v, dict(signal, month=False)) == "D"


def test_rounding_can_erase_month_not_quarter():
    prices = [1000, 1000, 1000, 1004, 1004, 1003]
    for stress in (True, False):
        v = features(prices, 1, stress)
        signal = wave([v] * 4)
        assert signal["quarter"] and signal["month"] != stress
        assert actions(v, signal) == ("" if stress else "PBCD")
