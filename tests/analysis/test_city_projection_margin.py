import math

import pytest

from scripts.analysis.run_city_projection_margin import decide, passes


@pytest.mark.parametrize("s", [-1, 1])
def test_strength_requires_both_and_consistent_months(s):
    f = dict.fromkeys("UQTDZB", s * 3)

    def call(a, b):
        result = decide(f, [[a * s] * 6, [b * s] * 6])
        assert result["forecast_sign"]["M"] == s
        return [s * result["forecast_pct"][k] for k in "BMNX"]

    assert call(-1, -1) == [-1.5, 1, -1.5, 3]
    assert call(-1, -0.1) == [1, 1, 3, 3]
    positive = 100 * math.expm1(0.06 * s) * s
    assert call(-1, 1) == pytest.approx([(3 + positive) / 3, (3 + positive) / 3, 3, 3])
    mixed = decide(f, [[-s] * 5 + [0], [-s] * 6])
    assert mixed["forecast_pct"]["B"] == s
    assert decide(f, None)["forecast_pct"]["B"] == 3 * s
    f["Z"] = -s
    assert call(-1, -1) == [3] * 4


def test_direction_guard_and_equal_margin():
    amount = 100 * math.expm1(0.06)
    f = dict.fromkeys("UQTDZB", -amount)
    assert decide(f, [[1] * 6] * 2)["forecast_pct"]["B"] == -amount / 3
    assert decide(dict.fromkeys("UQTDZB", 0), [[1] * 6] * 2)["forecast_pct"]["M"] == 0


def test_both_sides_and_interval_must_hold():
    g: dict = {
        "changes": {"mae_delta_pp": -0.1},
        "truth": {"1": {"mae_delta_pp": 0}, "-1": {"mae_delta_pp": -0.2}},
        "intervals": {12: [-0.2, -0.01], 24: [-0.2, 0]},
    }
    assert passes(g, False) and not passes(g, True)
    g["intervals"][24][1] = -0.02
    assert passes(g, True)
    g["truth"]["1"]["mae_delta_pp"] = 0.01
    assert not passes(g, False)
