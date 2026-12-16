"""Ties must be resolved in order and not consume extra seats."""

from fractions import Fraction
from itertools import permutations

import pytest

from scripts.analysis.city_resale_lowsplit import allocate, book


def pool(scores):
    return {
        k: {"scores": {"S": a, "W": b, "C": a + b}, "truth": t}
        for k, (a, b, t) in enumerate(scores)
    }


def test_exact_against_independent_orders():
    rows = pool([(9, 9, 1), (9, 5, -1), (2, 5, 1), (1, 5, -1)])
    policies, limits = allocate(rows)
    counts = [0] * 4
    hits = []
    for a in permutations(rows):
        first = max(a, key=lambda k: rows[k]["scores"]["S"])
        for b in permutations(rows):
            other = sorted(
                [k for k in b if k != first], key=lambda k: -rows[k]["scores"]["W"]
            )[:2]
            picks = [first, *other]
            for k in picks:
                counts[k] += 1
            hits.append(sum(rows[k]["truth"] > 0 for k in picks))
    assert policies["P"] == {k: Fraction(n, len(hits)) for k, n in enumerate(counts)}
    assert limits == (min(hits), max(hits)) == (1, 2)


@pytest.mark.parametrize("n", [0, 1, 2, 3])
def test_small_or_empty(n):
    z, b = allocate(pool([(1, 1, 1)] * n))
    assert b == (n, n)
    assert all(sum(w.values()) == n for w in z.values())


def test_mismatched_label_rejected():
    e = {"origin": "2024-01-12", "city": "a", "truth": 1, "pct": 1}
    with pytest.raises(ValueError, match="unmatched"):
        book([e], [{**e, "baseline": -2, "pct": 2}])
