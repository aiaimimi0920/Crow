from datetime import date
from fractions import Fraction
from itertools import combinations

import pytest

from scripts.analysis.city_resale_peerbond import chance, decide, groups, links, ranks
from src.analysis.six_month.contracts import add_months


def test_rank_ties_and_demeaning_include_all_tied_peers():
    ticks = {"a": [995], "b": [995], "c": [1000], "d": [1005]}
    assert ranks(ticks) == {"a": -2, "b": -2, "c": 1, "d": 3}
    others = {"a": [3, 5], "b": [1, 3], "c": [1, 1], "d": [11, 6]}
    assert groups([2, 4], others) == (["a", "b"], ["d"])
    assert groups([2, 2], others) == (list(others), list(others))


def test_precise_majority_probability_without_replacement():
    for k in range(1, 9):
        for n in range(9):
            counts = [sum(i < n for i in ids) for ids in combinations(range(8), k)]
            assert chance(8, n, k) == Fraction(
                sum(2 * x > k for x in counts), len(counts)
            )


def test_disjoint_votes_no_intervention_on_ties_or_flat():
    votes = {"a": (1, -1), "b": (-1, 1), "c": (-1, -1), "d": (-1, -1)}
    link = (list(votes), ["a"], votes)
    f = {"A": 1.0, "D": 0.6, "N": -0.5}
    p, _ = decide(f, (999, 999), link)
    assert p["B"] == p["A"] == 1
    assert p["P"] == p["Y"] == -0.5
    votes["a"] = (-1, -1)
    assert decide(f, (999, 1000), link)[0]["B"] == -0.5
    assert decide(f, (1000, 999), link)[0]["B"] == 1
    assert decide({**f, "A": 0}, (999, 999), link)[0]["B"] == 0
    assert decide(f, (999, 999), None)[0]["B"] == 1


def test_quarter_is_not_used_to_choose_peers_and_publication_is_required():
    m = date(2022, 1, 1)
    day = "2022-02-15"

    def panel(keys):
        return {
            add_months(m, i): {
                "public_by_day": day,
                "ticks": {k: [1000 + (i % 3 - 1) * j] for j, k in enumerate(keys)},
            }
            for i in range(-38, 1)
        }

    local, ref = panel("ab"), panel("cdef")
    before = links(local, ref, m, day)["a"]
    ref[m]["ticks"]["c"] = [990]
    after = links(local, ref, m, day)["a"]
    assert before[:2] == after[:2] and before[2] != after[2]
    with pytest.raises(ValueError, match="overlapping"):
        links(local, local, m, day)
    ref[add_months(m, -3)]["public_by_day"] = "2022-02-16"
    with pytest.raises(ValueError, match="unpublished"):
        links(local, ref, m, day)
    assert links(local, ref, add_months(m, -1), day) == {}
