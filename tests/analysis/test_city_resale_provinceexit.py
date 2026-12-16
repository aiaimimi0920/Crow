from itertools import combinations

import pytest

from scripts.analysis.city_resale_provinceexit import (
    audit,
    decide,
    majority_probability,
    votes,
)


def test_exact_null():
    for n in range(1, 8):
        for m in range(1, n + 1):
            for r in range(n + 1):
                groups = list(combinations(range(n), m))
                count = sum(2 * sum(i < r for i in group) > m for group in groups)
                assert majority_probability(n, r, m) == count / len(groups)


def test_strict_majority():
    assert decide(0, 0, 0, True) == ""
    assert decide(2, 1, 2, True) == "CD"
    assert decide(3, 2, 1, True) == "PAC"
    assert decide(2, 2, 2, False) == "A"
    assert decide(2, 2, 2, True) == "PABCD"


@pytest.mark.parametrize("h", [1, -1])
def test_new_joiners_and_zeros_do_not_vote(h):
    mapping = dict.fromkeys("abcd", "x")
    mapping["d"] = "y"
    old = {k: {"J": h, "N": h} for k in mapping}
    new = {**old, "b": {"J": -h, "N": -h}, "c": {"J": 0, "N": 0}}
    ticks = dict.fromkeys(mapping, 1000 - h)
    assert votes(old, new, ticks, mapping)["a"]["flags"] == "C"
    old["c"] = {"J": -h, "N": -h}
    result = votes(old, new, ticks, mapping)
    assert result["a"]["peers"] == ["b"]
    assert result["a"]["flags"] == "PABCD"
    assert result["a"]["probability"] == 0.5
    assert "d" not in result


def test_diagnostic_uses_peers_not_own_label():
    switch = {"peers": ["b"], "probability": 1, "counter": True}
    row = {
        "origin": "2021-03-12",
        "switches": {"a": switch},
        "cities": {
            "a": {"forecast_sign": {"J": 1}, "observed_sign": 1, "flags": "PA"},
            "b": {"observed_sign": -1},
        },
    }
    result = audit([row], ["a", "b"], {"a": "湖北", "b": "湖北"})
    assert result["oracle_net"] == -1
    assert result["oracle_ceiling_stressed"] == 0
