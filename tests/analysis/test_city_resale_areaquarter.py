import pytest

from scripts.analysis.city_resale_areaflow import latest
from scripts.analysis.city_resale_areaquarter import (
    attribution,
    available,
    delta,
    dependencies,
    select,
    timing,
)


def test_quarterly_difference_and_radius():
    assert dependencies("2015-03") == {"2015-03": 1, "2014-03": -1}
    q = dependencies("2020-12")
    assert q == {"2020-12": 1, "2019-12": -1, "2020-09": -1, "2019-09": 1}
    data = {
        m: {"values": {"北京": [v, 2 * v, 3 * v, 1]}}
        for m, v in zip(q, [9, 8, 7, 5], strict=True)
    }
    assert delta(data, q, "北京") == (-1, -5, 2)
    with pytest.raises(ValueError):
        dependencies("2020-11")


def test_late_previous_report_must_not_backfill():
    series = {m: {"available": "2019-06-01"} for m in dependencies("2019-06")}
    series["2019-03"]["available"] = "2019-08-12"
    w = {"origin": "2019-08-12", "issued_on": "2019-08-12"}
    w["credit"] = latest(series, w)
    assert available(series, w) == ("gap", {}, {})


def test_quarter_one_does_not_use_preceding_december():
    data = {m: {"available": "2019-05-01"} for m in dependencies("2019-03")}
    w = {"origin": "2019-05-12", "issued_on": "2019-05-12"}
    w["credit"] = latest(data, w)
    assert available(data, w) == ("first", dependencies("2019-03"), {})


def test_turn_requires_previous_support_beyond_both_rounding_bounds():
    assert select(1, True, (-3, -5, 2), (4, 2, 2)) == "PWADE"
    assert select(-1, False, (3, 5, 2), (-5, -2, 2)) == "WFCE"
    assert select(1, True, (-3, -4, 2), None) == "ABDE"
    assert select(1, True, None, None) == "D"


def test_repeated_inputs_hit_multiple_positive_events_once():
    assert timing(
        [({"a", "b"}, 4), ({"b", "c"}, 5), ({"d"}, 3), ({"e"}, 1), ({"e"}, -3)]
    ) == {"ceiling": 13, "without_two": 1}
    assert timing([]) == {"ceiling": 0, "without_two": 0}


def test_turn_uses_union_of_two_quarters():
    c = {"observed_sign": -1, "forecast_sign": {"J": 1, "F": -1, "E": -1}}
    w = {
        "cities": {"宜昌": c},
        "credit": {"month": "2019-12", "prior": "2018-12"},
        "basis": "later",
        "now": dependencies("2019-12"),
        "previous": dependencies("2019-09"),
    }
    h = attribution([w], "F")
    assert len(h["source_table"]) == 6 and h["source_table"]["2019-09"] == 1
    assert h["drop_one_table"] == 0
