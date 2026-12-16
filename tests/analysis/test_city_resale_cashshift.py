from datetime import date

import pytest

from scripts.analysis.city_resale_cashshift import flags, pair, replay, weaker
from scripts.analysis.city_resale_firmflow import balances, snapshot


def test_calendar_predecessor_and_stale_parent():
    b = balances()["湖北"]
    t = "2019-01-12"
    latest = snapshot(b, t, t)
    x = pair(b, t, t, latest)
    assert latest["month"] == "2018-11"
    assert x["prior"]["month"] == "2018-10"
    with pytest.raises(ValueError, match="different current"):
        pair(b, t, t, {})
    b[date(2017, 7, 1)]["status"] = "sector_excess"
    y = pair(b, t, t, latest)
    assert y["prior"]["state"] == "invalid" and not y["both"]


def test_quarter_rounding_overlap_and_equality():
    assert not weaker([1001] * 3 + [1000] * 3)
    assert weaker([1002] * 3 + [1000] * 3)
    with pytest.raises(ValueError, match="quarters"):
        weaker([1000] * 5)


def test_no_double_count_or_backfill():
    info = {"latest": True, "both": True}
    slow = [1005] * 3 + [1001] * 3
    assert flags(False, True, info, slow) == "PBCD"
    assert flags(True, True, info, slow) == "PABCD"
    assert flags(False, True, info, slow[::-1]) == "C"
    assert flags(False, True, dict(info, both=False), slow) == "D"
    assert flags(True, False, None, []) == "PA"
    assert flags(False, False, None, []) == ""
    assert flags(False, True, {"latest": False}, []) == ""


def test_early_origins_without_sector_reports_keep_the_original_call():
    at = "2011-10-12"
    cal = {date(2011, m, 1): (date(2011, m + 1, 15), {"武汉": 1001}) for m in (6, 7, 8)}
    prices = {
        "2011-08": {
            "public_by_day": "2011-09-15",
            "ticks": {"resale": {"武汉": [1001, 1002]}},
        }
    }
    c = {
        "flags": "",
        "rank": {},
        "observed_pct": -1,
        "observed_sign": -1,
        "forecast_sign": {"J": 1},
        "forecast_pct": dict.fromkeys("NLJA", 2),
    }
    w = {
        "origin": at,
        "issued_on": at,
        "reference_month": "2011-08",
        "firmflow": {"湖北": {"state": "stale"}},
        "cities": {"武汉": c},
    }
    tape = replay([w], cal, prices, {"湖北": {}}, 2)
    assert tape[0]["cities"]["武汉"]["forecast_pct"]["P"] == 2
