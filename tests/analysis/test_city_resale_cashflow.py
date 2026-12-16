import numpy as np

from scripts.analysis.city_resale_cashflow import (
    audit,
    features,
    measures,
    predict,
    update,
)


def test_pre_turn_only():
    f = {"U": -1, "N": -2}
    assert features(f, 1000, 0, [0] * 9)
    assert features(f, 1001, 0, [0] * 9) is None
    assert features({**f, "U": 1}, 999, 0, [0] * 9) is None
    assert features(f, 999, 0, None) is None


def test_calendar_month_is_one_unit_and_intercept_unpenalized():
    state = np.diag([0.0] + [6.0] * 13), np.zeros(14)
    v = [1] + [0] * 13
    for _ in range(35):
        update(state, [(v, 1)] * 4)
    assert predict(state, v) == {}
    update(state, [(v, 0)] * 100)
    assert all(abs(q - 35 / 36) < 1e-10 for q in predict(state, v).values())


def test_difference_of_log_growth():
    raw = {
        k + "_yoy_tenths": v
        for k, v in zip(
            ("deposit", "mortgage", "residential", "home_value", "sales_value"),
            (0, 20, -100, 100, 20),
            strict=True,
        )
    }
    z = measures(raw)
    assert np.isclose(z[3], np.log(1100 / 900)) and z[4] == 0
    assert measures({**raw, "deposit_yoy_tenths": None}) is None


def test_zero_risk_and_clipped_one_have_valid_bins():
    def c(v):
        return {
            "risk": dict.fromkeys("BDLVFP", v),
            "forecast_sign": {"N": 1},
            "observed_sign": -1,
        }

    z = audit(
        [
            {"origin": f"{year}-{i:02}-12", "cities": {"a": c(1), "b": c(0)}}
            for year in (2020, 2021)
            for i in range(1, 13)
        ]
    )
    assert z["risk"]["B"]["bins"]["9"] == [24, 1, 24]
    assert z["risk"]["L"]["brier"] == 0.5 and z["bounds"]["12"] == [0, 0]
