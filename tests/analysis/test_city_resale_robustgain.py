import numpy as np
import pytest

from scripts.analysis.city_resale_robustgain import align, changes, clears, simultaneous


def test_correlated_columns_share_draws_and_constant_gain_cannot_pass():
    draws = np.array([[1.0, -1.0, 0.0], [-1.0, 1.0, 0.0], [0.0, 0.0, 0.0]])
    z = simultaneous(np.zeros(3), draws)
    assert z == {"active": 2, "critical": 1.0, "lower": [-1.0, -1.0, None]}
    assert not clears(
        {"joint": {12: {"bounds": {"F-J": {"hit_pp": 1, "mae_reduction_pp": None}}}}},
        "F-J",
    )


def test_duplicate_metric_does_not_multiply_evidence():
    x = np.arange(10.0)[:, None]
    a = simultaneous(x.mean(0), x)
    b = simultaneous(np.repeat(x.mean(), 3), np.tile(x, (1, 3)))
    assert b["critical"] == pytest.approx(a["critical"])
    assert b["lower"] == pytest.approx(a["lower"] * 3)


def test_no_change_and_nonfinite():
    assert simultaneous(np.zeros(2), np.zeros((5, 2)))["lower"] == [None, None]
    with pytest.raises(ValueError, match="nonfinite"):
        simultaneous(np.zeros(1), np.array([[np.inf], [1.0]]))


def test_gains_positive_when_both_metrics_improve():
    c = {
        "observed_pct": 2.0,
        "observed_sign": 1,
        "forecast_pct": {"J": 1, "N": -2},
        "forecast_sign": {"J": 1, "N": -1},
    }
    assert changes([{"cities": {"北京": c}}], "J", "N").tolist() == [[1, 3]]


def test_reject_same_origin_with_changed_truth():
    a = {
        "origin": "2023-12-12",
        "issued_on": "2023-12-12",
        "target_month": "2024-06",
        "label_ready": "2024-07-15",
        "cities": {"北京": {"observed_pct": 1, "observed_sign": 1}},
    }
    b = {
        **a,
        "issued_on": "2023-12-15",
        "cities": {"北京": {"observed_pct": 2, "observed_sign": 1}},
    }
    with pytest.raises(ValueError, match="different targets"):
        align([a], [b])
