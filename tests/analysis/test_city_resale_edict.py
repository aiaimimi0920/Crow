"""Separate legal timing, report availability, direction and price comparisons."""

from datetime import date

import pytest

from scripts.analysis.city_resale_edict import apply, calls, latest
from scripts.analysis.run_city_resale_edict import COLUMNS, parse


def record(effective="2023-09-01"):
    t = "2023-08-31"
    raw = f"{COLUMNS}\n武汉,{t},1,1,credit,{effective},x,scope,AP202308310000000000,{'a' * 64},2026-12-14T01:00:00+08:00"
    refs = {
        "AP202308310000000000": (t, "2023-09-02", "a" * 64, "2026-12-14T01:00:00+08:00")
    }
    return parse(raw.encode(), refs, {"武汉"})["武汉"][0]


def test_issue_needs_both_clocks_and_lag_does_not_overlap():
    r = record()
    assert not latest([r], date(2023, 9, 2))
    assert latest([r], date(2023, 12, 2)) == r
    v = calls([r], date(2023, 12, 3))
    assert not v["D"] and v["L"] == r
    assert record("2023-10-01")["ready"] == "2023-10-01"


def test_undated_news_never_becomes_confirmed():
    r = record("")
    v = calls([r], date(2023, 9, 3))
    assert v["Y"] and not v["D"] and not v["C"]
    assert latest([r], date(2023, 10, 1)) is None


def test_conflict_and_bad_timestamp():
    r = record()
    assert not latest([r, {**r, "sign": -1}], date(2023, 9, 3))
    with pytest.raises(ValueError, match="chronology"):
        record("2027-01-10")


def test_tied_local_trend_and_relative_recovery_are_distinct():
    v = calls([record()], date(2023, 9, 5))
    p = apply(-2, v, [999] * 6, 2 * 998**3)
    assert p["R"] == p["D"] == p["Y"] == 1
    assert p["C"] == p["B"] == p["X"] == -2
    assert apply(-2, v, [998] * 3 + [999] * 3, 2 * 999**3)["B"] == 1
    assert set(apply(0, v, [998] * 3 + [999] * 3, 0).values()) == {0}
