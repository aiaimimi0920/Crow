from datetime import date

import pytest

from scripts.analysis.city_financing import (
    SWITCH,
    policy,
    predict,
    rate_calendar,
    replay,
)
from scripts.analysis.city_financing_metrics import decision, evaluate, opportunities
from scripts.analysis.city_size_vote import change, reconstruct
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

AS_OF = date(2026, 12, 12)
ISSUE = date(2021, 3, 12)


def rate(day, bp, series="lpr"):
    return {
        "series": series,
        "annual_bp": bp,
        "effective_or_quote_day": day,
        "input_available_at": f"{AS_OF}T09:00:00+08:00",
    }


def example():
    return [
        rate("2015-10-24", 490, "benchmark"),
        rate("2019-08-20", 485),
        rate("2019-09-20", 485),
        rate("2019-10-21", 485),
        rate("2019-11-20", 480),
        rate("2019-12-20", 480),
    ]


def test_switch_and_repeated_rates_are_not_events():
    cal = rate_calendar(example(), "publication_proxy", AS_OF)
    assert policy(cal, SWITCH.replace(day=7))["annual_bp"] == 490
    assert policy(cal, SWITCH)["annual_bp"] == 485
    assert policy(cal, SWITCH)["state"] == "unchanged"
    assert policy(cal, date(2019, 11, 19))["state"] == "unchanged"
    assert policy(cal, date(2019, 11, 20))["change_bp"] == -5
    state = policy(cal, date(2019, 12, 21))
    assert state["event"] == "2019-11-20" and state["latest"] == "2019-12-20"


def test_strict_clock_uses_taken_date_not_old_announcement():
    cal = rate_calendar(example(), "retrieval", AS_OF)
    assert policy(cal, date(2019, 12, 21))["state"] == "unavailable"
    assert not policy(cal, AS_OF)["cut"]


def test_last_change_is_what_counts_and_left_edge_is_open():
    rows = [rate("2012-07-06", 655, "benchmark"), rate("2014-11-22", 615, "benchmark")]
    cal = rate_calendar(rows, "publication_proxy", AS_OF)
    assert policy(cal, date(2015, 5, 21))["cut"]
    assert not policy(cal, date(2015, 5, 22))["cut"]
    rows.append(rate("2015-03-01", 640, "benchmark"))
    cal = rate_calendar(rows, "publication_proxy", AS_OF)
    assert policy(cal, date(2015, 2, 28))["cut"]
    assert policy(cal, date(2015, 3, 1))["state"] == "hike"


def test_incomplete_or_impossible_rate_calendar_fails():
    rows = example()
    for bad in (rows + rows[-1:], rows[:3] + rows[4:], list(reversed(rows))):
        with pytest.raises(ValueError, match="calendar"):
            rate_calendar(bad, "publication_proxy", AS_OF)
    for value in (
        "2026-12-12",
        "2018-01-01T10:00:00+08:00",
        "2026-12-13T04:00:00+08:00",
    ):
        with pytest.raises(ValueError, match="calendar"):
            rate_calendar(
                [{**rows[-1], "input_available_at": value}], "retrieval", AS_OF
            )


def prices():
    cal = {}
    for i in range(-4, 7):
        m = add_months(ISSUE.replace(day=1), i)
        xs = [99.7, 99.9 if i == -2 else 99.7, 100, 100.2] if i < 1 else [100.1] * 4
        cal[m] = (
            add_months(m, 1).replace(day=16),
            dict(zip(TRAIN_CITIES, xs, strict=True)),
        )
    return cal


@pytest.mark.parametrize(
    ("cut", "sign", "state", "expected"),
    [
        (True, 1, "usable", True),
        (False, 1, "usable", False),
        (True, -1, "usable", False),
        (True, 0, "rounding", False),
        (True, 0, "scope_break", False),
    ],
)
def test_exact_intersection_and_no_restriction_to_price_improvement(
    cut, sign, state, expected
):
    cal = prices()
    end = date(2021, 1, 1)
    trend = {k: change(cal, end, 3, k) for k in TRAIN_CITIES}
    pred = predict(cal, end, ISSUE, trend, {"cut": cut}, {"state": state, "sign": sign})
    for i, k in enumerate(TRAIN_CITIES):
        f = pred[k]["forecast_pct"]
        alt = -trend[k] / 2
        assert f["candidate"] == (alt if i < 2 and expected else trend[k])
        assert f["with_price"] == (alt if i == 1 and expected else trend[k])
        assert f["credit_only"] == (alt if i < 2 and sign > 0 else trend[k])
        assert f["rate_only"] == (alt if i < 2 and cut else trend[k])


def test_unavailable_price_and_misaligned_reference():
    cal = prices()
    end = date(2021, 1, 1)
    with pytest.raises(ValueError, match="drift"):
        predict(
            cal,
            end,
            ISSUE,
            dict.fromkeys(TRAIN_CITIES, 10),
            {"cut": False},
            {"state": "stale"},
        )
    with pytest.raises(ValueError, match="unavailable"):
        predict(cal, end, ISSUE.replace(day=17), {}, {"cut": False}, {"state": "stale"})


def test_only_settle_after_forecast_and_reject_leaked_outcomes():
    cal = prices()
    end = date(2021, 1, 1)
    base = reconstruct(cal, end, ISSUE)
    w = {
        "origin": str(ISSUE),
        "issued_on": str(ISSUE),
        "last_observation": "2021-01",
        "target_month": "2021-09",
        "cities": {k: {"forecast_pct": base[k]} for k in TRAIN_CITIES},
    }
    rates = rate_calendar(example(), "publication_proxy", AS_OF)
    forecast = replay(
        {d: r for d, r in cal.items() if d <= end}, rates, {}, w, "forward", ISSUE
    )
    assert forecast == replay(cal, rates, {}, w, "forward", ISSUE)
    for k, c in w["cities"].items():
        c.update(observed_pct=change(cal, date(2021, 9, 1), 6, k), observed_sign=1)
    with pytest.raises(ValueError, match="forward"):
        replay(cal, rates, {}, w, "forward", ISSUE)
    settled = replay(cal, rates, {}, w, "initial", AS_OF)
    assert (
        settled["cities"]["北京"]["forecast_pct"]
        == forecast["cities"]["北京"]["forecast_pct"]
    )
    assert opportunities([settled])["all"]["up"] == 2
    w["cities"]["北京"]["observed_sign"] = -1
    with pytest.raises(ValueError, match="target"):
        replay(cal, rates, {}, w, "initial", AS_OF)


def test_one_cut_can_cause_many_correlated_calls():
    cells = {
        k: {
            "forecast_pct": dict.fromkeys(
                (
                    "initial",
                    "pivot",
                    "previous",
                    "rate_only",
                    "credit_only",
                    "with_price",
                ),
                -1.0,
            )
            | {"candidate": 0.5},
            "forecast_sign": {
                "initial": -1,
                "candidate": 1,
                "pivot": -1,
                "previous": -1,
                "credit_only": -1,
                "rate_only": -1,
                "with_price": -1,
            },
            "observed_sign": 1,
            "observed_pct": 0.5,
        }
        for k in TRAIN_CITIES
    }
    rows = [
        {
            "origin": f"2021-0{i}-12",
            "cities": cells,
            "credit": {"state": "usable", "sign": 1},
            "rate": {
                "cut": True,
                "event": "2021-01-20",
                "series": "lpr",
                "state": "cut",
            },
        }
        for i in (2, 3)
    ]
    x = evaluate(rows, aggregate=False)
    assert x["all"]["opportunity"]["both"]["origins"] == 2
    assert x["all"]["opportunity"]["both"]["n"] == 8
    assert x["by_event"]["2021-01-20"]["excluding"]["n"] == 0
    assert x["all"]["opportunity"]["other"]["up_rate"] is None
    result = decision({"aggregate": {"initial": x, "revision": x}, "sizes": {}})
    assert not result["checks"]["exclude_event"]
    assert not result["checks"]["both_regimes"]
    assert not result["eligible_for_independent_validation"]
