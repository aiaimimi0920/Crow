from collections import Counter
from itertools import product
from random import Random

import numpy as np

from scripts.analysis.city_resale_lagfront import (
    ceilings,
    fit,
    optima,
    point,
    take,
    witness,
)


def test_minimal_optimum_including_unseen_coordinates():
    points = list(product(range(3), repeat=2))
    valid = []
    for flags in product([0, 1], repeat=len(points)):
        chosen = {p for p, f in zip(points, flags, strict=True) if f}
        if all(
            (x, y) in chosen for i, j in chosen for x, y in points if x >= i and y <= j
        ):
            valid.append(chosen)
    rng = Random(20261215)
    for _ in range(80):
        q = Counter({p: rng.randrange(-2, 3) for p in points if rng.randrange(2)})
        scores = [sum(q[p] for p in s) for s in valid]
        expected = set.intersection(
            *(s for s, v in zip(valid, scores, strict=True) if v == max(scores))
        )
        f, best = fit(q)
        assert best == max(scores)
        assert {xy for xy in points if take(f, xy)} == expected


def test_monotonicity_can_force_no_action():
    assert fit(Counter({(1, 1): 1, (2, 0): -1})) == ([], 0)
    assert not take([(0, 1)], None)
    assert fit(Counter()) == ([], 0)


def test_scope_and_order():
    c = {"evidence": {"local": True, "votes": {"A": [3, 4], "P": [2, 4]}}, "own": False}
    assert point(c, "P") == (0.75, 0.5)
    assert point(c, "A") == (0.5, 0.75)
    assert point(c, "B") == (0.75, 0)
    assert point(c, "C") == (0.75, -0.5)
    assert point(c, "D") is None
    assert point(c, "V") == (0.75, 0.5)


def test_reoptimize_after_deleting_losses():
    rows = [(0, "a", 1, 1, 1, 1), (1, "b", -1, 2, 0, -1)]
    keep = np.array([[True, True], [True, False], [False, True]])
    assert optima([e[3:] for e in rows], keep).tolist() == [0, 1, 0]
    scores, n = ceilings(rows, keep, True)
    assert n == 1 and scores.tolist() == [1, 1, 0]


def test_target_month_witness_excludes_six_starts():
    rows = [(i, k, 1, 1, 1, 1) for i in [0, 5, 6, 11] for k in "ab"]
    seq = [{"origin": "2015-01-12"}] * 13
    assert witness(seq, "ab", rows, False) == ["a", "2015-07", "2016-01"]
    rows += [(12, k, 1, 1, 1, 1) for k in "ab"]
    assert witness(seq, "ab", rows, False) is None
    assert witness(seq, "ab", [], False) == ["a", "2015-02", "2015-03"]
