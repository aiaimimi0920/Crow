import numpy as np

from scripts.analysis.city_resale_spellscale import (
    PAIRS,
    adjust,
    nearest,
    select,
    stress,
)


def test_summary_covers_all_frozen_baselines():
    assert set("LBNJK") <= set("-".join(PAIRS).split("-"))


def test_clip_and_unrestricted_reversal():
    assert adjust(-2, (-10, -2)) == {"P": -1, "S": -1, "E": -2, "R": 3, "V": -1}
    assert adjust(2, (8, 4)) == {"P": 3, "S": 2, "E": 3, "R": 6, "V": 3}
    assert adjust(-2, (-4, 5))["R"] == -2
    assert adjust(0, None) == dict.fromkeys("PSERV", 0)


def test_spacing_ties_and_group_exclusion():
    points = [("a", j, [1] * 6, (j, j + 1)) for j in range(25)]
    points.extend([("a", 12, [1] * 6, (20, 21)), ("b", 12, [0] * 6, (100, 100))])
    result = nearest(select(points, "b"), np.zeros(6, dtype=int))
    assert result == (16, 17)
    assert nearest(select(points[:-3], "b"), [1] * 6) is None
    assert select(points, "a") is None


def test_month_tie_prefers_newest():
    past = [(1, j, [0], (j, j)) for j in range(26)]
    assert nearest(select(past, 2), [0]) == (13, 13)


def test_drop_two_best_years_and_phases():
    cell = {"forecast_pct": {"P": 1, "L": 2}, "observed_pct": 0, "observed_sign": 0}
    rows = [
        {"origin": t, "cities": {"北京": cell}}
        for t in ("2023-01-12", "2024-09-12", "2025-12-12")
    ]
    result = stress(rows)
    assert result["outside"] == result["drop_two"] == -1
    assert result["without_bj_sz"] == 0 and sum(result["phases"]) == -3
