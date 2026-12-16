from datetime import date

import pytest

from scripts.analysis.city_resale_downblock import pressure
from scripts.analysis.run_city_resale_downblock import audit


def test_rolling_omission_crosses_december_and_can_fail_where_calendar_passes():
    sample = [
        (date(2019, 12, 1), 8, 8),
        (date(2020, 1, 1), 8, 8),
        (date(2021, 1, 1), 2, 0),
    ]
    q = pressure(sample, 8)
    assert q["min_weight"][0] == 2
    assert q["annual_weight"] == 10
    assert set(q["rates"]) == set("ABD")
    assert q["rates"]["D"] == pytest.approx(1 / 6)
    assert q["rates"]["B"] == pytest.approx(8.5 / 11)


def test_omission_is_twelve_actual_months_not_twelve_eligible_rows():
    sample = [(date(2018, 5, 1), 10, 10), (date(2019, 5, 1), 10, 0)]
    q = pressure(sample, 10)
    assert q["min_weight"][0] == 10
    assert q["rates"]["P"] == pytest.approx(0.5 / 11)
    assert q["rates"]["C"] == q["rates"]["A"] == 0.5


def test_keep_undeleted_estimate_and_reject_weak_parent():
    sample = [(date(2019, 7, 1), 4, 0)]
    assert pressure(sample, 4)["lowest"] == (0.1, None)
    with pytest.raises(ValueError, match="insufficient"):
        pressure(sample, 5)


def test_missing_exposure_not_in_shared_loss():
    cell = {
        "forecast_sign": {"J": -1},
        "observed_sign": 1,
        "flags": "A",
        "block_p": {"A": 0.7},
    }
    info = {
        "lowest": (0.1, "2014-11"),
        "min_weight": (1, "2014-08"),
        "rates": {"A": 0.7},
    }
    stats = audit([{"cities": {"x": cell}, "block": {"g": info}}], ["x"], "g")
    assert stats["shared"]["P"]["brier"] is None
    assert stats["zero_missing"]["P"]["brier"] == 1
    assert stats["counts"]["unsupported_rises"] == 1
