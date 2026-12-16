import pytest

from scripts.analysis.city_resale_keepcall import costs, decide


def test_hold_does_not_invert_the_new_magnitude():
    p, chance = decide(-2, 0.25, [0] * 51, [0] * 16)
    assert p["B"] == p["G"] == p["H"] == 0.25
    assert p["D"] == p["F"] == p["R"] == 1
    assert chance == {16: 1, 51: 1}
    with pytest.raises(ValueError, match="strict"):
        decide(-2, 0, [0] * 51, [0] * 16)


def test_combined_pool_need_not_match_either_subpanel():
    p, chance = decide(2, -0.4, [2] * 51, [-2] * 16)
    assert p["B"] == p["G"] == 2 and p["R"] == -1
    assert chance[16] > 0 and chance[51] == 0
    with pytest.raises(ValueError, match="incomplete"):
        decide(2, -0.4, [0] * 51, [0] * 15)


def test_report_distinguishes_error_from_hit_count():
    p, _ = decide(-2, 0.25, [0] * 51, [0] * 16)
    q = costs([{"forecast_pct": p, "observed_pct": 0.25}])
    assert q["B-N"] == -2.25 and q["B-D"] == -0.75
    assert q["initial_abs"] == 0.25 and q["updated_abs"] == 2
