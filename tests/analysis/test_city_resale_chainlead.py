import json
from datetime import date, timedelta

import pytest

from scripts.analysis.city_equity_source import COLUMNS
from scripts.analysis.city_resale_chainlead import audit, observe
from scripts.analysis.city_resale_chainlead_source import FIRST_WEEK, parse, reconcile


def sample(start, last):
    days = [start + timedelta(days=i) for i in range(65)]
    prices = {
        k: {days[0]: 100, days[63]: v}
        for k, v in zip(("980048", "980028", "399317", "399393"), last, strict=True)
    }
    return days, prices, str(days[-1])


def test_strict_prior_returns_and_equality():
    days, data, at = sample(FIRST_WEEK, [98, 99, 100, 100])
    assert observe(days, data, str(days[63])) == {"skip": "history"}
    q = observe(days, data, at)
    assert q["flags"] == "PABCD" and not q["property"]
    assert q["stop"] == str(days[63])
    data["980048"][days[63]] = 100
    assert observe(days, data, at)["flags"] == "B"
    with pytest.raises(ValueError, match="stale"):
        observe(days, data, str(days[-1] + timedelta(days=1)))


def test_whole_window_controls_not_just_endpoints():
    q = observe(*sample(FIRST_WEEK - timedelta(days=1), [100, 99, 102, 101]))
    assert q["flags"] == "PAB" and q["property"]
    q = observe(*sample(date(2016, 10, 5), [90, 95, 100, 99]))
    assert q == {"skip": "conflict"}


def test_weekend_stamp_maps_to_last_session_and_bad_close_fails():
    thu, fri = date(2024, 4, 4), date(2024, 4, 5)
    assert reconcile({thu: 9}, {fri: 9}, {fri}, "week") == {thu}
    with pytest.raises(ValueError, match="different closing"):
        reconcile({thu: 9}, {fri: 10}, set(), "week")
    with pytest.raises(ValueError, match="duplicate"):
        reconcile({thu: 9}, {thu: 9, fri: 9}, set(), "week")


def test_daily_change_and_percent_are_separate_checks():
    rows = [
        ["2020-07-10", 99, 100, 100, 99, 99, -1, "-1.00%", 0, 0, None],
        ["2020-07-09", 100, 100, 100, 99, 100, 0, "0.00%", 0, 0, None],
    ]
    data = {
        "indexCode": "980048",
        "indexName": "国证建材",
        "data": rows,
        "item": COLUMNS,
    }

    def read():
        raw = json.dumps({"code": 200, "total": 2, "data": data})
        return parse(raw, "980048", "day")

    assert read()[0][FIRST_WEEK] == 99
    for change, pct in [(0, "-1.00%"), (-1, "-1.01%")]:
        rows[0][6:8] = [change, pct]
        with pytest.raises(ValueError, match="inconsistent"):
            read()


def test_anomaly_is_diagnostic_only_and_2021_target_is_excluded():
    w = {
        "origin": "2020-07-12",
        "reference_month": "2020-05",
        "chain": {"start": "2020-04-01", "stop": "2020-07-09", "property": False},
        "cities": {"k": {"flags": "PAB", "broad_stall": True, "observed_sign": -1}},
    }
    votes = audit([w], ["k"], {date(2020, 5, 15)})["votes"]
    assert votes["all"]["only_chain"] == votes["other_prices"]["net"] == 1
    assert "clean" not in votes and "other_targets" not in votes
