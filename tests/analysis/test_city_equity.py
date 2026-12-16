import json
from datetime import date
from decimal import Decimal

import pytest

from scripts.analysis.city_equity import compare, decide, project, score
from scripts.analysis.city_equity_source import (
    COLUMNS,
    CONFLICT,
    Quotes,
    read,
    reconcile,
    relative,
)


def daily():
    rows = [
        ["2017-01-04", 103, 105, 101, 98, 103, 3, "3%", 30, 31, None],
        ["2017-01-03", 100, 101, 98, 97, 100, 1, "1%", 31, 32, None],
    ]
    return {
        "code": 200,
        "total": 2,
        "data": {
            "indexCode": "399393",
            "indexName": "国证地产",
            "item": COLUMNS.copy(),
            "data": rows,
        },
    }


def test_close_selection_and_month_end_discrepancy():
    assert read(json.dumps(daily()).encode(), "399393", "day")[date(2017, 1, 4)] == 103
    last = date(2020, 1, 23)
    monthly = {date(2020, 1, 31): 4, CONFLICT: 3}
    days = {CONFLICT: 2, date(2020, 1, 22): 3, last: 4}
    assert reconcile(days, monthly) == {CONFLICT: 3, last: 4}
    with pytest.raises(ValueError, match="month close"):
        reconcile(days, {date(2020, 1, 31): 5, CONFLICT: 2})
    with pytest.raises(ValueError, match="month stamp"):
        reconcile(days, {date(2020, 1, 29): 4, CONFLICT: 2})


@pytest.mark.parametrize(
    "failure", ["code", "columns", "order", "close", "count", "change", "stamp"]
)
def test_rejects_changed_daily_quote(failure):
    raw = daily()
    s = raw["data"]
    row = s["data"][0]
    if failure == "code":
        s["indexCode"] = "399317"
    elif failure == "columns":
        s["item"][5] = "open"
    elif failure == "order":
        s["data"].reverse()
    elif failure == "close":
        row[5] = False
    elif failure == "count":
        raw["total"] = 1
    elif failure == "stamp":
        row[0] = "2017-01-07"
    else:
        row[6] = 2.98
    with pytest.raises(ValueError):
        read(json.dumps(raw).encode(), "399393", "day")


def quotes(anchor=100):
    dates = [
        CONFLICT,
        date(2016, 12, 30),
        date(2017, 1, 11),
        date(2017, 1, 12),
        date(2017, 1, 17),
        date(2017, 1, 18),
        date(2017, 1, 31),
    ]
    data = {
        k: (Decimal(x), Decimal(100))
        for k, x in zip(dates, [100, 104, 102, 81, 99, 135, 110], strict=True)
    }
    return Quotes(
        tuple(dates),
        data,
        {CONFLICT: (Decimal(anchor), Decimal(100)), dates[1]: data[dates[1]]},
        date(2026, 12, 13),
    )


def values(pivot=True, vote=False):
    return {
        "initial": 2,
        "pivot": -1 if pivot else 2,
        "vote": -1 if vote else 2,
        "union": -1 if pivot or vote else 2,
        "recency": -0.2,
    }


def window():
    return {
        "origin": "2017-01-12",
        "issued_on": "2017-01-12",
        "last_observation": "2016-11",
        "target_month": "2017-07",
        "label_ready": "2017-08-18",
        "cities": {
            "北京": {"forecast_pct": values(), "observed_pct": 1, "observed_sign": 1}
        },
    }


def test_initial_and_revision_never_use_same_day_close_or_label():
    w = window()
    first = project(w, "initial", quotes())
    assert first["signal"] == {
        "anchor": "2016-11-30",
        "stop": "2017-01-11",
        "sessions": 2,
        "side": 1,
        "different_anchor": False,
    }
    assert first["cities"]["北京"]["event"] == "veto"
    assert "observed_sign" not in first["cities"]["北京"] and "label_ready" not in first
    assert compare(list(score(w, "initial", quotes())["cities"].values()))["net"] == 1
    w["cities"]["北京"] = {"forecast_pct": values()}
    assert project(w, "initial", quotes()) == first
    w.update(issued_on="2017-01-18", last_observation="2016-12")
    revision = project(w, "revision", quotes())
    assert revision["signal"]["stop"] == "2017-01-17"
    assert revision["signal"]["anchor"] == "2016-12-30"
    assert revision["cities"]["北京"]["event"] == "keep"
    with pytest.raises(ValueError, match="calendar"):
        project(w, "initial", quotes())


def test_disputed_versions_must_agree_and_before_launch_has_no_signal():
    assert quotes(101).signal("2016-11", "2017-01-12", actual=False)["different_anchor"]
    with pytest.raises(ValueError, match="conflicting"):
        quotes(102).signal("2016-11", "2017-01-12", actual=False)
    assert quotes().signal("2016-11", "2017-01-12", actual=True) is None
    assert quotes().signal("2012-07", "2012-09-12", actual=False) is None
    with pytest.raises(ValueError, match="insufficient"):
        quotes().signal("2017-01", "2017-03-12", actual=False)
    assert relative((Decimal(5), Decimal(10)), (Decimal(6), Decimal(12))) == 0


@pytest.mark.parametrize(
    "pivot,vote,side,category",
    [
        (True, False, None, "missing"),
        (True, False, 0, "keep"),
        (True, False, -1, "keep"),
        (True, False, 1, "veto"),
        (False, True, 1, "other"),
        (False, False, -1, "other"),
        (True, True, 1, "other"),
    ],
)
def test_only_pivot_without_vote_can_be_cancelled(pivot, vote, side, category):
    for sign in (-1, 1):
        f = {k: v * sign for k, v in values(pivot, vote).items()}
        call = decide(f, side * sign if side else side)
        assert call["event"] == category
        assert (
            call["forecast_pct"]["candidate"]
            == f["initial" if category == "veto" else "union"]
        )
        assert "candidate" not in f
