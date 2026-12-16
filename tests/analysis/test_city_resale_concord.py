from fractions import Fraction
from itertools import combinations

import pytest

from scripts.analysis.city_resale_concord import decide, support


@pytest.mark.parametrize("a,b", [(3, 4), (4, 3), (5, 5), (2, 2)])
def test_random_arms_against_complete_small_partitions(a, b):
    for v in range(a + b + 1):
        yes = set(range(v))
        flags = []
        for chosen in combinations(range(a + b), a):
            cnt = len(yes.intersection(chosen))
            flags.append(cnt > a // 2 and v - cnt > b // 2)
        assert Fraction(sum(flags), len(flags)) == support(a, b, v) == support(b, a, v)


def test_pooled_majority_can_conceal_opposition():
    flags, p = decide(51, 16, 51, 0)
    assert flags["F"] and flags["I"] and not flags["A"] and not flags["B"]
    assert p > Fraction(1, 2)
    flags, p = decide(51, 16, 26, 9)
    assert flags["B"] and not flags["H"]
    assert 0 < p < Fraction(1, 2)


def test_impossible_ballot_is_rejected():
    with pytest.raises(ValueError, match="invalid ballot"):
        support(51, 16, 68)
