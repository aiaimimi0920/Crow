from datetime import date, timedelta

import pytest

from scripts.analysis.city_registered_volume import (
    CSV,
    History,
    Record,
    compare,
    guangzhou,
    read,
    snapshot,
    sources,
    trend,
)
from scripts.analysis.run_city_registered_gz import predict, replay
from src.analysis.six_month.contracts import add_months


def test_dates_and_breaks() -> None:
    data = sources()["广州"]
    assert len(data) == 63
    assert snapshot(data, date(2022, 2, 12))["status"] == "invalid_period"
    assert snapshot(data, date(2026, 2, 27))["status"] == "ok"
    assert snapshot(data, date(2026, 2, 28))["status"] == "mixed"
    a = snapshot(data, date(2025, 4, 12))
    assert a["status"] == "ok" and a["lag"] == 1 and len(a["districts"]) == 11
    assert a["bounds"][-1] == (8797, 8797, 28)


def test_invalid_rows_and_reconciliation() -> None:
    m = date(2025, 1, 1)
    with pytest.raises(ValueError, match="publication"):
        Record(m, m, m - timedelta(days=1), 3)
    with pytest.raises(ValueError, match="district"):
        Record(m, m, m, 13, (1,) * 11)
    rows = read(CSV)
    rows[0]["ytd"] = "9"
    with pytest.raises(ValueError, match="cumulative"):
        guangzhou(rows)
    with pytest.raises(ValueError, match="calendar"):
        guangzhou(rows[1:])


def test_robust_total_and_no_single_spike() -> None:
    assert compare([(10, 15, 20)], [(15, 18, 20)]) == 0
    assert compare([(10, 10, 10)], [(11, 11, 12)]) == -1

    def series(v: list[int]) -> dict:
        return trend([(x, x, 30) for x in v])

    a = series([10, 10, 10, 9, 9, 100])
    assert a["net"] == 1 and a["steady"] == 0 and a["last"] == 1
    b = series([10, 10, 10, 11, 12, 10])
    assert b["net"] == 1 and b["steady"] == 0
    c = series([10, 10, 10, 11, 9, 14])
    assert c["steady"] == 1 and c["robust"] == 0
    assert series([10, 10, 10, 7, 8, 7])["robust"] == -1
    with pytest.raises(ValueError, match="six"):
        trend([])


def test_gap_and_strict_release_day() -> None:
    at = date(2024, 8, 12)
    d: History = {}
    for i in range(-7, 0):
        m = add_months(at.replace(day=1), i)
        e = add_months(m, 1) - timedelta(days=1)
        d[m] = [Record(m, e, at if i == -1 else e + timedelta(days=1), 100)]
    assert snapshot(d, at)["lag"] == 2
    assert snapshot(d, at + timedelta(days=1))["lag"] == 1
    m = date(2024, 3, 1)
    d[m] = [Record(m, m.replace(day=31), date(2024, 4, 1), 100, indexed=True)]
    assert snapshot(d, at)["status"] == "gap"
    assert snapshot(d, at, True)["status"] == "ok"


def test_repeat_and_district_breadth() -> None:
    pos: dict = {"lag": 2, "steady": 1, "net": 1, "districts": [1] * 5 + [0] * 6}
    z = predict(-2, -1, pos, pos, 1)["forecast_pct"]
    assert z["B"] == z["repeat"] == z["up"] == 1
    assert z["W"] == z["fresh"] == z["down"] == -2 and z["H"] == -1
    assert not predict(-2, 1, pos, pos, 1)["flip"]
    pos["districts"][5] = 1
    assert predict(-2, -1, pos, pos, 0)["forecast_pct"]["W"] == 1


def test_initial_does_not_read_updated_prices_or_later_release() -> None:
    w = {
        "origin": "2024-04-12",
        "issued_on": "2024-04-17",
        "label_ready": "2024-11-15",
        "cities": {
            "广州": {"forecast_pct": {"I": -2}, "observed_pct": 1, "observed_sign": 1}
        },
    }
    r = replay([w], [w], sources(), "I")[0]
    assert r["issued_on"] == w["origin"]
    assert r["cities"]["广州"]["volume"]["published"] < w["origin"]
