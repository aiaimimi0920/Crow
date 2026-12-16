from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET, calendars, forecast, replay, votes
from scripts.analysis.city_barometer_metrics import decision, probability, summary
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months


def source(keys, *, day=15, price=99.9):
    return {
        "observation_month": "2013-01",
        "public_by_day": f"2013-02-{day}",
        "input_available_at": "2026-12-12T20:00:00+00:00",
        "city_indices": dict.fromkeys(keys, price),
    }


def cell(u=0.2, flag=None):
    return {
        "forecast_pct": {"union": u},
        "warning": flag,
        "high_risk": True,
        "pooled": {"p": {"risk": 0.75}},
        "excluded": None,
        "observed_pct": -1,
        "observed_sign": -1,
    }


def window():
    return {
        "origin": "2013-02-12",
        "issued_on": "2013-02-18",
        "target_month": "2013-08",
        "label_ready": "2013-09-16",
        "cities": {k: cell() for k in TRAIN_CITIES},
    }


def test_strict_opposition_includes_flat_in_denominator_not_in_votes():
    ten = {"up": 0, "down": 10, "flat": 6}
    eleven = {"up": 0, "down": 11, "flat": 5}
    assert forecast(cell(), ten)["forecast_pct"]["candidate"] == 0.2
    c = forecast(cell(), eleven)
    assert c["forecast_pct"]["candidate"] == -0.1
    assert c["agreement"] == 2.5 / 16
    assert c["pooled"] == {"b2": 0.75, "b3": (2.25 + 2.5 / 16) / 4}
    assert c["excluded"] is None
    assert forecast(cell(0), eleven)["pooled"] is None
    assert forecast(cell(), None)["forecast_pct"]["candidate"] == 0.2


def test_control_without_risk_and_negative_direction():
    up = {"up": 11, "down": 5, "flat": 0}
    a = forecast(cell(-0.3), up)
    assert a["forecast_pct"] == {"union": -0.3, "candidate": -0.3, "unfiltered": 0.15}
    assert forecast(cell(-0.3, True), up)["forecast_sign"]["candidate"] == 1
    assert forecast(cell(-0.299), up)["forecast_sign"]["candidate"] == 1


def test_latest_required_release_and_no_carry_or_hindsight():
    a = source(BASKET[:8])
    b = source(BASKET[8:], day=18)
    pub, actual = calendars([a], [b])
    w = window()
    cities = TRAIN_CITIES
    jan = date(2013, 1, 1)
    assert votes(pub, jan, date(2013, 2, 17)) is None
    assert votes(actual, jan, date(2026, 12, 12)) is None
    assert votes(actual, jan, date(2026, 12, 13))["down"] == 16
    assert votes(pub, date(2013, 2, 1), date(2013, 4, 12)) is None
    result = replay([w], "revision", cities, pub, actual)[0]
    assert result["basket"]["down"] == 16
    w["cities"][cities[0]].update(observed_sign=1, observed_pct=2)
    after = replay([w], "revision", cities, pub, actual)[0]
    for key in ("forecast_pct", "pooled"):
        assert after["cities"][cities[0]][key] == result["cities"][cities[0]][key]
    with pytest.raises(ValueError, match="unaligned"):
        replay([w], "initial", cities, pub, actual)
    w["issued_on"] = w["origin"]
    early = replay([w], "initial", cities, pub, actual)[0]
    assert early["basket"] is None
    assert early["cities"][cities[0]]["forecast_pct"]["candidate"] == 0.2


def test_reject_wrong_basket_values_and_early_actual_clock():
    a = source(BASKET[:8])
    b = source(BASKET[8:])
    with pytest.raises(ValueError, match="invalid barometer"):
        calendars([a], [source((*BASKET[8:-1], TRAIN_CITIES[0]))])
    for v in (float("nan"), 0, True):
        with pytest.raises(ValueError, match="invalid"):
            calendars([source(BASKET[:8], price=v)], [b])
    pub, _ = calendars([a], [b])
    with pytest.raises(ValueError, match="unexpected live"):
        replay([window()], "revision", TRAIN_CITIES, pub, pub)


def test_probability_and_direction_keep_different_denominators():
    rows = []
    for i in range(36):
        cs = {}
        for k, u in enumerate((0.1, -0.1)):
            c = forecast(cell(u), {"up": 1, "down": 15, "flat": 0})
            c.update(
                observed_sign=-1 if k == 0 else 1, observed_pct=-1 if k == 0 else 1
            )
            c["excluded"] = c["pooled"] if k == 0 else None
            cs[k] = c
        rows.append(
            {
                "cities": cs,
                "origin": str(add_months(date(2020, 1, 12), i)),
                "basket": {},
            }
        )
    g = summary(rows)
    assert g["scores"]["candidate"]["hits"] == 36
    assert g["n"] == g["pooled"]["n"] == 72
    assert g["excluded"]["n"] == 36
    assert g["excluded"]["b3"] == ((2.25 + 1 / 16) / 4) ** 2
    assert g["intervals"][24]["candidate"]["hit_delta_pp"] == [50, 50]
    stages = {k: {"all": g, "recent": g} for k in ("initial", "revision")}
    assert all(decision(stages)["direction"].values())
    g["intervals"][12]["candidate"]["hit_delta_pp"][0] = 0
    assert not decision(stages)["direction"]["blocks"]
    with pytest.raises(ValueError, match="no matched"):
        probability([], "pooled")


def test_partial_months_are_weighted_by_available_forecasts_not_by_month():
    rows = []
    for i in range(36):
        c = forecast(cell(), {"up": 16, "down": 0, "flat": 0})
        c["observed_sign"] = 1 if i % 2 else -1
        rows.append(
            {
                "origin": str(add_months(date(2020, 1, 12), i)),
                "cities": {0: c, 1: c if i % 2 else {"pooled": None}},
            }
        )
    g = probability(rows, "pooled")
    assert g["n"] == 54
    assert g["b2"] == pytest.approx((2 * 0.25**2 + 0.75**2) / 3)
    for bounds in g["intervals"].values():
        assert bounds == pytest.approx([g["b3"] - g["b2"]] * 2)
