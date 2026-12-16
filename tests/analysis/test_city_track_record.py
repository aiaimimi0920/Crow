from datetime import date

import pytest

from scripts.analysis.city_track_record import Record, walk
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months


def month(i):
    return add_months(date(2015, 1, 1), i)


def cal():
    return {
        month(i): (month(i + 1).replace(day=16), {"北京": 99, "武汉": 101})
        for i in range(-2, 40)
    }


def window(i):
    origin = str(month(i).replace(day=12))
    return {
        "origin": origin,
        "issued_on": origin,
        "reference_month": str(month(i - 2))[:7],
        "target_month": str(month(i + 6))[:7],
        "market_side": -1,
        "cities": {
            k: {"eligible": True, "forecast_pct": dict.fromkeys("UFAQ", 1)}
            for k in ("北京", "武汉")
        },
    }


def test_nonoverlap_maturity_and_same_city_only():
    prices = cal()
    rows = [window(i) for i in range(24)]
    calls, audit = walk(prices, "initial", rows)
    assert [
        i for i, w in enumerate(calls) if "B" in w["cities"]["北京"]["selected"]
    ] == [0, 6, 12, 18]
    assert calls[20]["cities"]["北京"]["wins"]["B"] == {"market": 2, "local": 0}
    assert calls[20]["cities"]["北京"]["forecast_pct"]["B"] == 1
    assert calls[21]["cities"]["北京"]["forecast_pct"]["B"] == -0.5
    assert calls[21]["cities"]["武汉"]["forecast_pct"]["B"] == 1
    assert calls[21]["cities"]["武汉"]["forecast_pct"]["M"] == -0.5
    assert calls[21]["cities"]["北京"]["wins"]["S"]["market"] == 13
    assert audit["北京"][0]["first_used"] == rows[9]["issued_on"]
    assert audit["北京"][0]["label_ready"] == str(month(7).replace(day=16))
    for j in range(18, 40):
        prices[month(j)][1]["北京"] = 150
    for w in rows:
        w["cities"]["北京"]["observed_sign"] = 1
    changed, _ = walk(prices, "initial", rows)
    assert changed[:21] == calls[:21]
    assert changed[21]["cities"]["北京"]["wins"]["B"]["local"] == 1
    assert [w["cities"]["武汉"] for w in changed] == [
        w["cities"]["武汉"] for w in calls
    ]


def test_flat_targets_do_not_grant_experience_or_reopen_skipped_dates():
    prices = cal()
    for i in range(1, 7):
        prices[month(i)][1]["北京"] = 100
    calls, _ = walk(prices, "initial", [window(i) for i in range(22)])
    last = calls[-1]["cities"]["北京"]
    assert last["wins"]["B"] == {"market": 2, "local": 0}
    assert last["forecast_pct"]["M"] == last["forecast_pct"]["B"] == 1


def test_extra_opportunities_change_only_expanded_book():
    rows = [window(i) for i in range(12)]
    rows[0]["cities"]["北京"]["eligible"] = False
    calls, _ = walk(cal(), "initial", rows)
    assert calls[0]["cities"]["北京"]["selected"] == ["N"]
    assert calls[1]["cities"]["北京"]["selected"] == ["B", "S"]
    assert calls[9]["cities"]["北京"]["wins"]["N"]["market"] == 1
    assert calls[9]["cities"]["北京"]["wins"]["B"]["market"] == 0


def test_clock_breaks_and_reserved_cities_stop():
    with pytest.raises(ValueError, match="reserved"):
        Record(next(iter(HOLDOUT_CITIES)))
    with pytest.raises(ValueError, match="schedule"):
        walk(cal(), "initial", [window(1), window(3)])
    r = Record("北京")
    r.call(window(0)["cities"]["北京"], -1, month(6))
    prices = cal()
    prices[month(2)] = (month(10), prices[month(2)][1])
    with pytest.raises(ValueError, match="unreleased"):
        r.advance(prices, month(7), month(9))
    assert not r.audit
