from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.city_rise_mass import decide, roll, signals
from src.analysis.six_month.contracts import add_months


@pytest.mark.parametrize("stage", ["initial", "revision"])
def test_cutoff_scoring_month_is_not_a_training_label(stage):
    start = date(2013, 1, 1)
    leads = {add_months(start, i): [1, 0, -1, 1, 0] for i in range(80)}
    ref = {
        m: (add_months(m, 1).replace(day=16), dict.fromkeys(BASKET, 100.1))
        for m in leads
    }
    last = add_months(start, 72)
    fits = roll(ref, leads, stage, last)
    m = min(fits)
    assert fits[m]["n"] == 36 and fits[m]["end"] == str(add_months(m, -1))
    for j in ref:
        if j >= m:
            ref[j][1].update(dict.fromkeys(BASKET, 99.9))
    after = roll(ref, leads, stage, last)[m]
    assert after["full"]["weights"] == fits[m]["full"]["weights"]
    assert after["features"][:4] == [-1, 1, 1, 1]
    ref[m] = (add_months(m, 2).replace(day=16), ref[m][1])
    with pytest.raises(ValueError, match="clock|unpublished"):
        roll(ref, leads, stage, last)


def test_same_day_financial_input_cannot_enter_either_clock():
    d = "2024-01-12"
    w: dict = {
        "origin": d,
        "issued_on": d,
        "reference_month": "2023-11",
        "target_month": "2024-07",
        "votes": {"S": 0, "W": -1, "C": 1},
        "equity": None,
    }
    assert signals([w], [w]) == {date(2024, 1, 1): [0, -1, 1, 0, 0]}
    w["equity"] = {"start": "2023-10-10", "stop": d, "realty": 1, "broad": 1}
    with pytest.raises(ValueError, match="late"):
        signals([w], [w])


@pytest.mark.parametrize("s", [1, -1])
def test_local_and_original_direction_are_both_required(s):
    f = {"full": {"value": -s * 0.25}, "price": {"value": -s * 0.75}}
    pct = dict.fromkeys("QTDZ", -s * 2)
    pct["U"] = s
    c = {"forecast_pct": pct, "ranks": {"M": s * 0.5}}
    v = decide(c, f)["forecast_pct"]
    assert v["B"] == v["X"] == s and v["M"] == v["N"] == -s * 2
    pct["U"] = -s
    v = decide(c, f)["forecast_pct"]
    assert v["B"] == -s * 2 and v["X"] == s
    assert decide(c, None)["forecast_pct"]["B"] == -s * 2
    pct["Z"] = 0
    assert decide(c, f)["forecast_pct"]["X"] == 0
