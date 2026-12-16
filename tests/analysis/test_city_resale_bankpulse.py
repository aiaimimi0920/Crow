from datetime import date

import pytest

from scripts.analysis.city_resale_bankpulse import current, predict, replay, signals
from scripts.analysis.city_resale_bankpulse_source import SPLIT, extract


def test_both_levels_must_be_printed_together():
    line = "贷款总体需求指数为59.5%，房地产企业贷款需求指数为43.7%"
    assert extract(["", line], "", "2022Q4") == (2, "43.7", "59.5")
    with pytest.raises(ValueError, match="unpaired"):
        extract(line.split("，"), "", "2022Q4")
    with pytest.raises(ValueError, match="recheck"):
        extract([""], "other", "2020Q4")
    assert extract([""], SPLIT, "2020Q4") == (2, "51.1", "71.6")


def test_same_day_paired_late_issues_and_staleness():
    a, b, c = date(2022, 12, 1), date(2023, 9, 1), date(2023, 12, 1)
    table = {a: {"by": "2022-12-27"}, b: {"by": "2024-03-22"}, c: {"by": "2024-03-22"}}
    assert current(table, "2024-03-12", "2024-03-22") is None
    assert current(table, "2024-04-12", "2024-04-12") == (table[c], table[a])
    assert current(table, "2024-05-12", "2024-05-12") is None
    table[a]["by"] = "2024-04-12"
    assert current(table, "2024-04-12", "2024-04-12") is None


def test_relative_must_separate_from_overall_and_from_rounding_noise():
    def view(x, y):
        return signals(({"ticks": [x, y]}, {"ticks": [400, 500]}))

    assert view(405, 503)["P"] == 0
    assert view(401, 498)["P"] == 0
    assert view(405, 515)["P"] == 0
    assert view(405, 502)["P"] == 1
    assert view(390, 501)["P"] == -1
    assert predict(2, 0, 999, view(390, 501))["P"] == 2
    assert predict(2, -2, 999, view(390, 501))["P"] == -1
    assert predict(2, -2, 999, signals(None))["P"] == 2


def test_never_feed_yesterdays_adjustment_back_into_the_switch():
    def month(i, v):
        cell = {
            "forecast_pct": {"N": v, "L": v},
            "tick": 1001,
            "observed_sign": 1,
            "observed_pct": 1,
        }
        return {
            "origin": f"2022-0{i}-12",
            "issued_on": f"2022-0{i}-12",
            "cities": {"甲": cell},
        }

    cal = {
        date(2022, 3, 1): {"by": "2022-03-30", "ticks": [420, 610], "q": "2022Q1"},
        date(2021, 3, 1): {"by": "2021-03-30", "ticks": [500, 600], "q": "2021Q1"},
    }
    rows = replay([month(3, -1), month(4, 1), month(5, 1)], cal)
    assert [w["cities"]["甲"]["forecast_pct"]["P"] for w in rows] == [-1, -0.5, 1]
    assert [w["first"] for w in rows] == [False, True, False]
