from collections import Counter
from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_resale_lagfront import fit, take
from scripts.analysis.city_resale_yearrank import apply, decile, features, frontier


def test_reverse_midrank_and_ties():
    x = {"a": 0, "b": 0, "c": 1, "d": -1}
    assert decile(x, "a", 1) == 5
    assert decile(x, "c", 1) == 1 and decile(x, "c", -1) == 8
    assert decile(dict.fromkeys("abc", 1), "a", -1) == 5


def test_intersection_matches_independent_refits():
    rng = np.random.default_rng(20261215)
    for n in range(5):
        grid = rng.integers(-2, 3, (n, 10, 7))
        grid[:, :, 0] = 0
        raw, robust = frontier(grid)
        alternatives = []
        for i in [-1, *range(n)]:
            v = grid.sum(0) if i < 0 else grid.sum(0) - grid[i]
            front, _ = fit(
                Counter({(x, y): int(v[x, y]) for x in range(10) for y in range(1, 7)})
            )
            alternatives.append(
                [sum(take(front, (x, y)) for y in range(1, 7)) for x in range(10)]
            )
        assert (
            raw == alternatives[0] and robust == np.min(alternatives, axis=0).tolist()
        )


def test_one_contributing_year_cannot_pass():
    grid: np.ndarray = np.zeros((3, 10, 4), dtype=int)
    grid[0, 8, 2] = 3
    assert frontier(grid) == ([0] * 8 + [2, 2], [0] * 10)
    grid[1, 8, 0] = 1
    with pytest.raises(ValueError):
        frontier(grid)


def test_decimal_amplitude_and_non_forecast_peers():
    m = date(2023, 3, 1)
    w = {
        "cities": {
            "a": {"forecast_pct": {"J": 0.07 + 0.03}},
            "b": {"forecast_pct": {"J": 0}},
        }
    }
    ticks = {k: 1000 for k in "abc"}
    printed = {m: {"ticks": {"new": ticks, "resale": ticks}}}
    panel = {
        date(2023, i, 1): {"a": [1000, 998], "b": [1000, 999], "c": [1000, 1001]}
        for i in range(1, 4)
    }
    assert features(w, m, "abc", {"resale": panel, "new": panel}, printed) == {
        "a": [1, 8, 0, 8, 8]
    }
    assert not features(w, m.replace(month=2), "abc", {}, {})


def test_application_no_coverage_change():
    c = {
        "observed_pct": 0,
        "observed_sign": 0,
        "rank": 1,
        "forecast_pct": dict.fromkeys("NLJ", 1),
    }
    rules = {k: list(range(10)) for k in "PABCD"}
    assert apply(c, [4, 3, 0, 3, 6], rules)["flags"] == "D"
    assert apply(c, None, rules)["forecast_pct"]["P"] == 1
