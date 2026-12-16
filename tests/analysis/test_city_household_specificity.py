import pytest

from scripts.analysis.run_city_household_specificity import shifted


def row(q, signal, truth, eligible=True):
    return {
        "lead": {
            "reports": [q],
            "delta": {"a": -signal},
            "quarter_delta": {"a": signal},
        },
        "cities": {
            "a": {
                "forecast_sign": {"Z": -1, "U": 1 if eligible else -1},
                "observed_sign": truth,
                "forecast_pct": {"Z": -2, "B": 1 if eligible and signal == 1 else -2},
            }
        },
    }


def test_quarter_rotation_holds_cities_and_months_together():
    g = shifted(
        [
            row("2020Q1", 1, 1),
            row("2020Q1", 1, 1),
            row("2020Q2", 0, -1),
            row("2021Q1", 0, 1),
        ]
    )
    assert g["rotated"]["histogram"] == {-1: 1, 1: 1, 2: 1}
    assert g["seasonal"]["histogram"] == {1: 1, 2: 1}
    assert g["delayed_net"] == -1


def test_delay_does_not_skip_missing_or_wrap_to_first_period():
    g = shifted([row("2020Q1", 1, -1), row("2020Q3", 0, 1), row("2020Q4", 1, -1)])
    assert g["delayed_net"] == 0 and g["seasonal"]["n"] == 1
    w = row("2020Q1", 1, 1)
    w["cities"]["a"]["forecast_pct"]["B"] = -2
    with pytest.raises(ValueError, match="zero shift"):
        shifted([w])
