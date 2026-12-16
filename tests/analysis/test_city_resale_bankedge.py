"""Session boundaries, action gates, and target replacement."""

from datetime import date
from fractions import Fraction

import pytest

from scripts.analysis.city_resale_bankedge import actions, aggregate, between, contrast
from scripts.analysis.city_resale_citybank_source import LARGE


def test_two_open_ends_and_missing():
    days = list(range(32))
    quotes = {k: dict.fromkeys(days, Fraction(1)) for k in (*LARGE, "a", "b", "c")}
    for d in (22, 23, 24, 25, 26, 27, 28, 29):
        quotes["a"][d] = Fraction(2 if d >= 26 else 0)
    q = between(days, quotes, 25, 29)
    assert q["old"] == [22, 24] and q["new"] == [26, 28]
    assert q["votes"]["a"] == [[-3, -3], [3, 3]]
    assert between(days, quotes, 25, 26) is None
    assert between(days, quotes, 23, 27) is None
    del quotes["b"][27]
    assert between(days, quotes, 25, 29) is None
    with pytest.raises(ValueError):
        between(days, quotes, 25, 32)


def test_holiday_and_no_day_lookahead():
    days = list(range(25)) + [27, 28, 29, 30]
    quotes = {k: dict.fromkeys(days, Fraction(1)) for k in (*LARGE, "a", "b", "c")}
    q = between(days, quotes, 26, 29)
    assert q["old"] == [23, 24] and q["new"] == [27, 28]
    del quotes["b"][29]
    assert between(days, quotes, 26, 29) == q
    del quotes[next(iter(LARGE))][24]
    assert between(days, quotes, 26, 29) is None


def test_arms_require_strict_agreement():
    swing = [[-2, -1], [1, 1]]
    assert actions(-1, 1001, swing) == "PB"
    assert actions(-1, 1001, swing[::-1]) == "CD"
    assert actions(-1, 1001, [[0, -2], [1, 1]]) == "B"
    assert actions(-1, 1000, swing) == ""
    assert actions(1, 999, [[1, 1], [-1, 0]]) == ""


def test_target_entry_minus_exit_not_six_month_sum():
    w = {
        "origin": "2024-01-12",
        "issued_on": "2024-01-12",
        "stable": {"a": 1, "b": 1},
        "quotes": {"votes": {"a": [[0, -1], [0, 2]], "b": [[0, 1], [0, 0]]}},
        "cities": {
            "a": {"observed_pct": 1, "observed_sign": 1},
            "b": {"observed_pct": -1, "observed_sign": -1},
        },
    }
    cal = {
        date(2024, m, 1): (date(2024, m, 18), {"a": 1000 + d, "b": 1000 - d})
        for m, d in enumerate([-5, 0, 0, 0, 0, 0, 10], 1)
    }
    assert contrast(w, cal, None) == {"n": 1, "mean": [-1, 2, 3, 2, 2, 4]}
    assert aggregate({"t": contrast(w, cal, "a")})["empty"] == 4000
    w["stable"]["b"] = -1
    assert contrast(w, cal, None)["n"] == 0
