"""Price excess must be strict and known on the issue date."""

from datetime import date

from scripts.analysis.city_resale_crest import YEAR, apply, market_limit


def test_equal_to_twice_median_not_extreme():
    ticks = [1010] + [1000] * 11
    v = (-500, None)
    threshold = YEAR // 100
    p = apply(1, ticks, threshold, threshold - 1, v, v)
    assert p["D"] == p["L"] == -0.5
    assert p["B"] == p["A"] == p["F"] == 1
    assert apply(1, ticks, threshold - 1, threshold, v, v)["B"] == -0.5


def test_no_volume_or_missing_reference():
    ticks = [990] + [1000] * 11
    p = apply(-2, ticks, 0, None, None, (1000, 1))
    assert p["S"] == p["F"] == 1
    assert p["B"] == p["A"] == -2
    assert apply(-2, ticks, None, None, (1000, 1), None)["B"] == -2


def test_market_limit_preserves_integer_precision_and_rejects_late_months():
    peers = {
        date(2018, i, 1): {
            "public_by_day": "2019-01-16",
            "ticks": {j: [1000 + j] for j in range(16)},
        }
        for i in range(1, 13)
    }
    m = date(2018, 12, 1)
    assert market_limit(peers, m, "2019-01-16") == 1007**12 + 1008**12 - 2 * YEAR
    assert market_limit(peers, m, "2019-01-15") is None
    assert market_limit(peers, date(2018, 11, 1), "2019-01-16") is None
