"""Sliced calendar adjustments and boundary conditions."""

from datetime import date

import pytest

from scripts.analysis.city_resale_bjshift import adjustments, periods
from scripts.analysis.run_city_resale_bjshift import notices


def test_apec_and_golden_week_are_separate():
    items = notices()
    assert periods("2014-11-12", items) == [[15, 16], [11, 12], [7, 12], [7, 12]]
    assert periods("2014-12-12", items) == [[15, 15], [10, 10], [10, 10], [8, 10]]
    items["apec"]["published"] = "2014-12-12"
    assert periods("2014-12-12", items)[-1] == [10, 10]
    items["2014"]["published"] = "2014-12-12"
    with pytest.raises(ValueError, match="missing"):
        periods("2014-12-12", items)


def test_makeup_year_and_cross_month():
    items = notices()
    off, work = adjustments(2012, items["2012"]["calendar"])
    assert date(2011, 12, 31) in work
    assert {date(2012, 4, 30), date(2012, 5, 1)} <= off
    assert date(2012, 5, 2) not in off
    assert date(2014, 4, 7) in adjustments(2014, items["2014"]["calendar"])[0]
    with pytest.raises(ValueError, match="interval"):
        adjustments(2014, "10月1日至7日放假，共6天。")
    with pytest.raises(ValueError, match="conflicting"):
        adjustments(2014, "10月4日放假。10月4日上班。")
