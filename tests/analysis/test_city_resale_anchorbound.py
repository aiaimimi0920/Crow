from fractions import Fraction

import numpy as np
import pytest

from scripts.analysis.city_resale_anchorbound import (
    HALF,
    ONE,
    ZERO,
    crossing,
    feasible,
    intervals,
    sweep,
)
from scripts.analysis.city_rolling import EPSILON_PP


def test_strict_opposition_at_boundary_and_finite_checks():
    assert crossing(-EPSILON_PP / 2, -1, 1) == ("right", ZERO)
    assert crossing(1, EPSILON_PP / 2, -1) == ("left", ONE)
    assert crossing(1, 0, 1) == ("none", None)
    assert crossing(1, 2, -1) == ("all", None)
    with pytest.raises(ValueError):
        crossing(float("nan"), 1, -1)


def test_coincident_threshold_can_leave_only_an_isolated_solution():
    grid = [ZERO, HALF, ONE]
    rows = [
        ("left", HALF, -1, Fraction(2)),
        ("right", HALF, -1, Fraction(2)),
        ("all", None, 1, Fraction(-1)),
    ]
    actions, net, loss = sweep(rows, grid)
    assert list(net) == [0, 0, 1, 0, 0]
    assert list(actions) == [2, 2, 1, 2, 2]
    assert loss == [1, 1, -1, 1, 1]
    assert intervals(net > 0, grid) == [
        {"lo": "1/2", "hi": "1/2", "include_lo": True, "include_hi": True}
    ]
    assert intervals(net == 0, grid) == [
        {"lo": "0", "hi": "1/2", "include_lo": True, "include_hi": False},
        {"lo": "1/2", "hi": "1", "include_lo": False, "include_hi": True},
    ]


def test_smallest_infeasible_set_can_need_three_requirements():
    masks = {
        k: np.array(v, dtype=bool)
        for k, v in zip(
            "abcd", [[1, 1, 0], [1, 0, 1], [0, 1, 1], [1, 1, 1]], strict=True
        )
    }
    assert feasible(masks, [ZERO, ONE])["conflict"] == list("abc")
    masks["d"][:] = False
    assert feasible(masks, [ZERO, ONE])["conflict"] == ["d"]


def test_rational_sweep_matches_direct_decisions():
    pairs = [(-1, 2), (4, -3), (-3, -1), (0, -1), (-1, 0)]
    rows = [
        (*crossing(m, v, 1), k % 2 * 2 - 1, Fraction(k - 2, 3))
        for k, (m, v) in enumerate(pairs)
    ]
    grid = sorted({ZERO, ONE} | {r[1] for r in rows if r[1] is not None})
    actions, net, loss = sweep(rows, grid)
    for i, a in enumerate(actions):
        x = (grid[i // 2] + grid[(i + 1) // 2]) / 2
        active = [
            k
            for k, (m, v) in enumerate(pairs)
            if 2 * ((1 - x) * m + x * v) < -Fraction(EPSILON_PP)
        ]
        assert a == len(active)
        assert net[i] == sum(rows[k][2] for k in active)
        assert loss[i] == sum(rows[k][3] for k in active)
