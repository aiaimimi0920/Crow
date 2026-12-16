from datetime import date

import pytest

from scripts.analysis.city_resale_overhang import (
    apply,
    calendar,
    decisions,
    matched,
    votes,
)
from src.analysis.six_month.contracts import add_months


def test_every_month_and_rollover():
    assert votes([[1000, 1000]] * 60) == (0, False, 0)
    assert votes([[999, 999]] * 60) == (37, True, 37)
    history = [[1000, 1000] for _ in range(60)]
    history[24][0] = 950
    assert votes(history) == (11, False, 36)
    history[24][1] = 950
    assert votes(history) == (36, False, 36)
    with pytest.raises(ValueError):
        votes(history[:59])


def test_rounding_and_majority():
    history = [[1000, 1000] for _ in range(60)]
    history[0][1] = 999
    assert votes(history) == (1, True, 0)
    assert decisions(18, True, 19, 999) == "YDF"
    assert decisions(19, False, 18, 999) == "POYV"
    assert decisions(37, True, 37, 1000) == "O"


def test_history_boundary():
    m = date(2020, 1, 1)
    table = {
        add_months(m, -i): {"public_by_day": "2020-02-15", "ticks": i}
        for i in range(60)
    }
    w = {"reference_month": "2020-01", "issued_on": "2020-02-15"}
    assert calendar(table, w) == list(range(60))
    with pytest.raises(ValueError):
        calendar(table, {**w, "issued_on": "2020-02-14"})
    assert calendar(table, {**w, "reference_month": "2019-12"}) == []


def test_same_month_control():
    tape = [
        {"origin": "a", "year": 999, "truth": x, "flags": f}
        for x, f in [(-1, "P"), (1, ""), (1, "")]
    ]
    tape.append({"origin": "b", "year": 995, "truth": 1, "flags": "P"})
    tape.append({"origin": "b", "year": 1000, "truth": -1, "flags": ""})
    v = matched(tape)
    assert (
        v["net"] == 0
        and v["contested_months"] == 1
        and v["excess"] == pytest.approx(4 / 3)
    )
    assert matched([])["blind"] == 0


def test_shrink_is_not_a_flip():
    c = {"forecast_pct": dict.fromkeys("LBNJKU", 1.2)}
    r = apply(c, "POYV")
    assert r["forecast_pct"]["V"] == 0.6 and r["forecast_pct"]["P"] == -0.6
    assert r["forecast_pct"]["U"] == r["forecast_pct"]["L"] == 1.2
