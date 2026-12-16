from datetime import date
from fractions import Fraction
from itertools import combinations

import pytest

from scripts.analysis.city_resale_peerpivot import chance, decide, evidence
from src.analysis.six_month.contracts import add_months


def test_strict_enrichment_and_minimum_two_against_enumeration():
    for k in range(1, 9):
        for n in range(9):
            counts = [sum(i < n for i in ids) for ids in combinations(range(8), k)]
            good = sum(x >= 2 and x * 8 > k * n for x in counts)
            assert chance(k, 8, n) == Fraction(good, len(counts))


def test_latest_local_price_must_not_already_oppose_the_existing_forecast():
    f = {"A": 1, "N": 0.9, "D": 1}
    votes = dict.fromkeys("abcdefgh", (1, 1, 1))
    link = ("abcd", "efgh", votes)
    votes["a"] = (1, -1, -1)
    votes["b"] = (1, -1, 0)
    p, _ = decide(f, (1001, 999), link)
    assert p["B"] == 1 and p["P"] == -0.5
    votes["b"] = (1, -1, -1)
    for x in (999, 1000, 1001):
        p, _ = decide(f, (x, 999), link)
        assert (p["B"] == -0.5) == (x > 1000)
        assert (p["R"] == -0.5) == (x < 1000)
        assert p["L"] == -0.5
    votes["e"] = votes["f"] = votes["a"]
    p, _ = decide(f, (1001, 999), link)
    assert p["B"] == p["C"] == 1 and p["Y"] == -0.5


def test_keep_both_quarters_out_of_training():
    m = date(2021, 1, 1)
    day = "2021-02-15"

    def panel(keys):
        return {
            add_months(m, i): {
                "public_by_day": day,
                "ticks": {k: [1000 + (i % 3 - 1) * j] for j, k in enumerate(keys)},
            }
            for i in range(-41, 1)
        }

    local, ref = panel("ab"), panel("cdef")
    before = evidence(local, ref, m, day)["a"]
    ref[add_months(m, -5)]["ticks"]["c"] = [990]
    after = evidence(local, ref, m, day)["a"]
    assert before[:2] == after[:2] and before[2] != after[2]
    ref[m]["public_by_day"] = "2021-02-16"
    with pytest.raises(ValueError, match="unpublished"):
        evidence(local, ref, m, day)
