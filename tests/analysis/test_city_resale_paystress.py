"""Income definitions, payment precision and release eligibility."""

import json
from datetime import date
from fractions import Fraction

import pytest

from scripts.analysis import city_resale_paystress as model
from scripts.analysis import city_resale_paystress_source as source
from scripts.analysis.run_city_resale_paystress import exposure


def test_income_scope_and_precision():
    assert source.scopes("2017Q2") == ["urban", "national"]
    assert source.scopes("2017Q3") == ["national"]
    text = "城镇居民家庭人均可支配收入6796元，同比增长14%，扣除价格因素，实际增长9.8%"
    assert source.extract("2012Q1", "urban", [text])["nominal_pct"] == "14"
    with pytest.raises(ValueError):
        source.extract("2012Q1", "urban", [text.replace("同比", "实际")])
    assert model.hurdle(500, 500, "14", 20, 1) > model.hurdle(500, 500, "14.0", 20, 1)
    joined = source.join(json.loads(source.TABLE.read_bytes()), source.rates())
    assert sum(len(v.get("income", {})) for v in joined.values()) == 65


def test_annual_payment_and_rounding():
    assert float(model.annuity(1000, 20)) == pytest.approx(
        0.05 / 12 / (1 - (1 + 0.05 / 12) ** -240)
    )
    assert model.hurdle(500, 500, "10.0", 20, 0) == Fraction(11, 10)
    assert model.hurdle(600, 500, "10.0", 20, 1) < model.hurdle(
        600, 500, "10.0", 20, 0
    ) + Fraction(1, 100)
    info = {
        "scope": "urban",
        "bp": 500,
        "old_bp": 499,
        "growth": {"urban": "7.3", "national": "8.0"},
    }
    f, s = model.predict(2, True, [1006] * 12, info)
    assert f["V"] == -1 and f["R"] == f["P"] == 2
    assert not any(s.values())
    f, s = model.predict(2, False, [1010] * 12, info)
    assert f["D"] == -1 and f["P"] == 2 and f["U"] == 2
    with pytest.raises(ValueError):
        model.predict(2, True, [1005] * 11, info)


def test_same_day_prior_and_staleness():
    d = date(2017, 6, 1)
    old = date(2016, 6, 1)
    rows = {
        d: {
            "strict": "2017-08-12",
            "quarter": "2017Q2",
            "income": {"urban": {"nominal_pct": "8.1"}},
            "bp": 500,
        },
        old: {"strict": "2017-08-13", "quarter": "2016Q2", "bp": 499},
    }
    assert not model.select(rows, "2017-08-12", "2017-08-12")
    assert not model.select(rows, "2017-08-12", "2017-08-13")
    assert model.select(rows, "2017-08-12", "2017-08-14")["scope"] == "urban"
    assert not model.select(rows, "2017-11-12", "2017-11-12")


def test_prior_and_current_report_excluded_together():
    def row(q, prev):
        return {
            "report": {"quarter": q, "previous": prev, "scope": "national"},
            "cities": {
                "甲": {
                    "eligible": True,
                    "observed_sign": -1,
                    "forecast_sign": {"P": -1, "L": 1},
                    "separate": {"national": True},
                }
            },
        }

    z = exposure([row("2020Q2", "2019Q2"), row("2021Q2", "2020Q2")])
    assert z["without_report"] == 0 and z["affected"]["2020Q2"] == 2
