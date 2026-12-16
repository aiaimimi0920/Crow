"""Clock, quote validation, peer exclusion and coverage regression."""

from datetime import date, timedelta
from fractions import Fraction

import pytest

from scripts.analysis.city_resale_citybank import candidate, signal
from scripts.analysis.city_resale_citybank_source import LARGE, bars, price


def sample():
    days = [str(date(2020, 1, 1) + timedelta(days=i)) for i in range(44)]
    values = {**dict.fromkeys(LARGE, 100), "北京": 101, "宁波": 100, "南京": 99}
    return days, {k: dict.fromkeys(days, Fraction(v, 100)) for k, v in values.items()}


def test_clock_and_completeness():
    days, x = sample()
    issue = days[42]
    assert signal(days, x, days[41]) is None
    s = signal(days, x, issue)
    assert s["last"] == days[41] and s["votes"]["北京"] == [[7] * 3] * 2
    assert s["votes"]["宁波"] == [[0] * 3] * 2
    x["北京"][issue] = Fraction(1, 2)
    assert signal(days, x, issue) == s
    del x["农业"][days[33]]
    assert signal(days, x, issue) is None
    with pytest.raises(ValueError):
        signal(days, x, "2021-01-01")


def test_ipo_and_peers():
    days, x = sample()
    del x["北京"][days[0]]
    assert signal(days, x, days[42]) is None
    x["杭州"] = dict.fromkeys(days, Fraction(103, 100))
    assert "北京" not in signal(days, x, days[42])["votes"]
    assert signal(days, x, days[43])["votes"]["北京"][1] == [7] * 3
    del x["北京"][days[30]]
    assert "北京" not in signal(days, x, days[43])["votes"]


def test_strict_filter():
    both = [[3, 1, 1], [2, 1, 5]]
    assert candidate(-1, 1000, both) is None
    assert candidate(0, 1001, both) is None
    assert candidate(-1, 1001, both) == {"actions": "PBC", "big": 1, "peer": 1}
    assert candidate(1, 999, both)["actions"] == "D"
    assert candidate(-1, 1001, [[1, 0, 1], both[1]])["actions"] == "C"


def test_invalid_quote():
    for value in ("0", "NaN", "1.001"):
        with pytest.raises(ValueError):
            price(value)
    row = ["2023-01-03", "3", "4", "5", "2", "100"]
    obj = {
        "code": 0,
        "data": {
            "sh601169": {
                "qt": {"sh601169": [1, "北京银行", "601169"]},
                "day": [row, row],
            }
        },
    }
    with pytest.raises(ValueError):
        bars(obj, "sh601169", "北京", "day", "2023-01-01", "2023-01-04")
