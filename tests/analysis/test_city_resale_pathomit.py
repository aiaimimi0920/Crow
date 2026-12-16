import numpy as np

from scripts.analysis.city_resale_pathomit import decide, refit, summary


def test_ties_missing_blocks_and_extrapolation_veto():
    inside = {"state": "in", "risk": {"a": 0.51}}
    edge = {"state": "high", "risk": {"a": 0.55}}
    tie = {"state": "in", "risk": {"a": 0.5}}
    cases = {
        "0": [inside],
        "1": [inside, tie],
        "6": [inside, edge],
        "12": [inside, {"months": 11}],
    }
    assert decide(summary(cases, "a")) == "D"
    cases["6"] = [inside]
    assert decide(summary(cases, "a")) == "PD"


def test_exclusion_does_not_pull_in_older_data():
    b = (np.ones((2, 1)), np.zeros(2), np.zeros(2))
    results = refit([b] * 12 + [None] * 24, 3, ["a"], {"k": np.ones(1)})
    assert len(results["6"]) == 31 and len(results["12"]) == 25
    assert results["6"][0] == {"months": 6}
    assert results["6"][12] == results["0"][0]
