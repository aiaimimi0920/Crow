from collections import defaultdict
from fractions import Fraction as F

import pytest

from scripts.analysis.city_spread_limit import analyze, sweep, threshold


def test_scale_breakpoint_requires_both_relative_votes():
    assert threshold(F(-2), F(1), F(3)) == F(1, 2)
    assert threshold(F(2), F(-1), F(-3)) == F(1, 2)
    assert threshold(F(2), F(0), F(-3)) is None
    assert threshold(F(-2), F(3), F(-1)) is None


def test_sweep_never_splits_ties_or_mixes_panel_specific_scales():
    x, y = "primary/initial/all", "external/initial/all"
    ev = {F(2): [(x, 1, 1, F(-1))], F(1): [(y, -1, 1, F(-1)), (x, -1, -1, F(1))]}
    out = sweep([x, y], ev)
    assert out["sets"] == 3
    assert out["separate_upper_net"] == {x: 1, y: 1}
    assert out["shared_passes"]["hits"] == 0


def test_error_and_sign_constraints_evaluated_on_identical_set():
    k = "primary/initial/all"
    ev = {F(1): [(k, 1, 1, F(1))], F(2): [(k, -1, 1, F(0))]}
    assert sweep([k], ev)["shared_passes"] == {
        "hits": 2,
        "both_directions": 2,
        "with_mae": 1,
    }


def window():
    return {
        "fit": {"centers_pct": {"3": -1}, "slopes": {"3": 1, "6": 1}},
        "observed_market_pct": -4,
        "cities": {
            "武汉": {
                "observed_pct": -2,
                "observed_sign": -1,
                "spread_pp": {"3": 2, "6": 3},
                "forecast_sign": {"Q": -1, "B": 1},
                "forecast_pct": {"Q": -2},
            }
        },
    }


def test_right_relative_direction_not_enough_to_cross_zero():
    row = window()
    result = analyze([row], "test", defaultdict(list))
    assert result == {
        "eligible": 1,
        "relative_right_but_lost": 1,
        "original_lost": 1,
        "spread_only_lost": 1,
    }
    row["cities"]["武汉"]["spread_pp"]["3"] = 1
    with pytest.raises(ValueError, match="reconstruction"):
        analyze([row], "test", defaultdict(list))
