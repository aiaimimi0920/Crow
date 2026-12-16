import pytest

from scripts.analysis.city_resale_relayfit import Fit, decide, follow, settle, vector


def test_preprint_does_not_count_turn_month_or_current_shock():
    ticks = [997, 997, 997, 1004, 999, 999, 1004]
    late = [997, 997, 997, 999, 999, 1003, 1004]
    assert follow([ticks, late], 1, 5) == [-0.25, 0.5]
    assert follow([ticks, late], 1, 6) == [0.4, 1]
    ticks[-1] = 990
    assert follow([ticks, late], 1, 5) == [-0.25, 0.5]
    assert vector(-1, [1, 1, -1, 0.25, 0.5, 0.4, 1]) == [
        1,
        -1,
        0.5,
        -1,
        -1,
        1,
        -0.25,
        0.5,
        -0.4,
        1,
    ]


def test_train_months_do_not_include_own_or_held_out_groups():
    h = {g: Fit() for g in ("fresh", "wide", "primary")}
    x = [1] * 10
    batch = {"a": {"x": x, "forecast_pct": {"A": 2}, "observed_pct": -2}, "b": {"x": x}}
    for _ in range(35):
        settle(batch, {"a": "fresh", "b": "primary"}, {"fresh", "wide"}, h)
    assert h["wide"].predict(x) is None
    settle(batch, {"a": "fresh", "b": "primary"}, {"fresh", "wide"}, h)
    assert h["wide"].predict(x)["S"] == pytest.approx([1, 3, -1])
    assert h["fresh"].n == 0 and h["primary"].n == 36


def test_gain_gate_and_separate_size_diagnostic():
    f = decide(2, -1, {"S": [0.2, -0.1, 0.4]})
    assert f["S"] == 2 and f["H"] == -1 and f["G"] == 3 and f["J"] == -1
    assert decide(2, 2, {"S": [0.2, 0.1, 0.4]})["G"] == -1
