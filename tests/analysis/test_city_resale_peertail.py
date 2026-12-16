from collections import Counter
from fractions import Fraction
from itertools import combinations

from scripts.analysis.city_resale_peertail import (
    alarm_probability,
    contrast,
    decide,
    ranking,
    tail,
)


def test_exact_tail_and_alarm_mass_across_discrete_draws():
    for k in range(1, 9):
        for total in range(9):
            counts = Counter(
                sum(i < total for i in ids) for ids in combinations(range(8), k)
            )
            alarm = 0
            for n, weight in counts.items():
                p = Fraction(
                    sum(w for c, w in counts.items() if c >= n), sum(counts.values())
                )
                assert tail(8, total, k, n) == p
                if p <= Fraction(1, 20):
                    alarm += weight
            assert alarm_probability(8, total, k) == Fraction(
                alarm, sum(counts.values())
            )
    assert tail(6, 3, 3, 3) == alarm_probability(6, 3, 3) == Fraction(1, 20)


def test_same_vote_count_depends_on_market_breadth():
    f = {"A": 1, "N": 2, "D": 1}
    votes = dict.fromkeys(range(16), (1, 1, 1))
    link = (range(4), range(12, 16), votes)
    for i in (0, 1, 2):
        votes[i] = (1, -1, -1)
    p, _ = decide(f, (1001, 999), link)
    assert p["B"] == p["C"] == -0.5
    for i in range(4, 9):
        votes[i] = (1, -1, -1)
    p, _ = decide(f, (1001, 999), link)
    assert p["C"] == -0.5 and p["B"] == 1


def test_rank_pairs_exclude_flats_and_different_sides_weight_months_equally():
    a = contrast(
        {
            1: [
                (False, 1, 998, 1, 3),
                (False, -1, 999, 2, 1),
                (False, -1, 995, 2, 1),
                (False, 0, 998, 3, 3),
            ],
            -1: [(False, 1, 999, 0, 1)],
        }
    )
    b = contrast({-1: [(False, 1, 1001, 1, 2), (False, -1, 1002, 1, 3)]})
    assert ranking([a, b], "near", "all")["month"] == 0.75
    assert ranking([a, b], "near", "all")["pair"] == 2.5 / 3
    assert ranking([a, b], "far", "one")["counts"] == {
        "wins": 1,
        "losses": 1,
        "ties": 0,
    }
    assert ranking([], "near", "one")["month"] is None
