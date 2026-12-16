"""Missing January, rounding, vintages and break dates."""

from datetime import date

from scripts.analysis.city_resale_bankyear import annual, evidence, flags


def test_common_month_without_january():
    points = {
        date(y, 4, 1): (date(y, 5, 20), x)
        for y, x in zip([2019, 2020, 2021], [100, 130, 140], strict=True)
    }
    q = evidence(points, date(2021, 6, 12), "武汉", 0)
    assert q["quarter"] == {"state": "missing"}
    assert q["annual"]["suspect"] and flags(q, 1) == "PBC"
    assert flags(q, -1) == ""
    assert evidence(points, date(2021, 5, 20), "武汉", 0)["state"] == "stale"
    assert evidence(points, date(2021, 5, 27), "武汉", 7)["state"] == "stale"


def test_scope_and_no_fallback():
    series = {date(2023, 1, 1): (date(2023, 2, 6), 200)}
    assert evidence(series, date(2023, 2, 12), "厦门", 0)["annual"]["state"] == "break"
    series = {
        date(2021, 4, 1): (date(2021, 5, 1), 250),
        date(2021, 5, 1): (date(2021, 6, 5), 290),
    }
    assert evidence(series, date(2021, 6, 12), "北京", 0)["month"] == "2021-05"


def test_rounding_and_base_effect():
    assert annual(302, 200, 100) == [-1, 0]
    assert annual(320, 200, 100) == [-1, 1]
    assert annual(400, 200, 100) == [0, 1]
    assert annual(100, 100, 100) == [0, 0]
