from itertools import combinations
from math import comb

import pytest

from scripts.analysis.city_resale_triples import support


@pytest.mark.parametrize("size", [8, 16, 20])
def test_exact_marginals_include_ineligible_cities_in_denominator(size):
    pool = list(range(size))
    scores = {i: float(-i) for i in pool if i % 7 != 5}
    scores[2] = scores[1] - 1e-10
    recent = {i: i % 3 == 1 for i in pool}
    for k, s in scores.items():
        count = sum(
            all(j in scores and s - scores[j] > 1e-8 for j in sub)
            and any(recent[j] for j in (k, *sub))
            for sub in combinations([u for u in pool if u != k], 3)
        )
        assert support(k, pool, scores, recent) == (count, comb(size - 1, 3))


def test_unanimity_needs_history_even_for_unique_leader():
    scores = {k: -k for k in range(8)}
    recent = dict.fromkeys(scores, False)
    assert support(0, scores, scores, recent) == (0, 35)
    recent[0] = True
    assert support(0, scores, scores, recent) == (35, 35)
