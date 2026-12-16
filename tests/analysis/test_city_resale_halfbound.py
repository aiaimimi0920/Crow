from fractions import Fraction as Q
from itertools import pairwise
from random import Random

from scripts.analysis.city_resale_halfbound import (
    ARMS,
    ceiling,
    frontier,
    passes,
    rolling,
)
from tests.analysis.test_city_resale_halfpath import IDS, sample


def test_scale_one_does_not_replace_coverage_anchor():
    assert "W" in ARMS and "U" not in ARMS


def test_exact_breakpoints_leave_both_sets_off_at_equality():
    items = [((Q(1), Q(0)), 1, -1), ((Q(1), Q(-2)), -1, 1), ((Q(-1), Q(2)), -1, 1)]
    assert frontier(items) == dict.fromkeys(
        ("unit", "unit_mae", "unbounded", "unbounded_mae"), 1
    )
    assert not passes(items[2][0], Q(1, 2))
    assert passes(items[2][0], Q(1, 2) + Q(1, 10**18))


def test_unbounded_tail_mae_and_stratification():
    items = [((Q(-1), Q(1)), 1, 1), ((Q(0), Q(1)), 1, -0.1), ((Q(1), Q(-2)), 1, -1)]
    assert ceiling(items)["separate"] == 3
    assert frontier(items)["unit_mae"] == 2
    assert frontier(items[:2]) == {
        "unit": 1,
        "unit_mae": 1,
        "unbounded": 2,
        "unbounded_mae": 1,
    }


def test_rational_sweep_matches_exhaustive_masks():
    rng = Random(139)
    for _ in range(25):
        rows = [
            (
                (Q(rng.randrange(-4, 5)), Q(rng.randrange(-4, 5))),
                rng.choice([-1, 1]),
                rng.randrange(-5, 5),
            )
            for _ in range(30)
        ]
        breaks = sorted(
            {Q(0), Q(1)} | {-p / q for (p, q), _, _ in rows if q and -p / q >= 0}
        )
        points = breaks + [(x + y) / 2 for x, y in pairwise(breaks)] + [breaks[-1] + 1]
        z = frontier(rows)
        for key in z:
            best = 0
            for x in points:
                if x > 1 and key.startswith("unit"):
                    continue
                batch = [(dy, de) for (a, b), dy, de in rows if a + b * x > 0]
                if not key.endswith("mae") or sum(v for _, v in batch) <= 0:
                    best = max(best, sum(v for v, _ in batch))
            assert best == z[key]


def test_online_scales_exclude_own_group_and_unpublished_quarters():
    rows, cal = sample()
    for r in cal.values():
        r["ticks"]["C"] = [999]
        r["ticks"]["A"] = [999]
        r["ticks"]["B"] = [999]
    table = rolling(rows, IDS, cal)
    assert table[rows[41]["origin"]]["all"]["values"] == [None, 1 / 3]
    assert table[rows[44]["origin"]]["all"]["values"] == [1 / 3, 1 / 3]
    assert table[rows[44]["origin"]]["fresh"]["values"] == [1, 1]
    assert table[rows[44]["origin"]]["wide"]["values"] == [0, 0]
