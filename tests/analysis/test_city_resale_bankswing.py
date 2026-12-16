"""Exact integer thresholds, ties and decomposition tests."""

import pytest

from scripts.analysis.city_resale_bankswing import bounds, candidate, decompose, vote


def test_exact_fraction_and_threshold():
    assert candidate(-0.3, {"n": 4, "local": 0.6, "overall": 0.0}) == {
        "R": "1/2",
        "Y": "1",
        "r": "5/3",
        "y": "10/3",
        "actions": "C",
    }
    assert candidate(-2, {"n": 4, "local": 0.6, "overall": -0.6})["actions"] == "PBCD"
    with pytest.raises(ValueError):
        vote(3, 0)


def test_tied_loss():
    row = {"origin": "2022-01", "h": 1, "R": "1", "Y": "0", "r": "1", "y": "0"}
    proof = bounds([dict(row, net=1), dict(row, net=-1, origin="2022-02")], True)[
        "all"
    ]["ry"]
    assert proof["cost"] == {"2022-01": ["2022-02"]}
    assert proof["single"]["max_net"] == 0


def test_contributions():
    cells = {
        k: {"observed_pct": v, "observed_sign": 1 if v > 0 else -1}
        for k, v in zip("abc", (1, -1, -3), strict=True)
    }
    v = decompose(
        [
            {
                "origin": "2022-01",
                "cities": cells,
                "pairs": [("a", "b", 1, -1), ("b", "c", -1, 1), ("a", "c", 1, 1)],
            }
        ]
    )
    assert v["effect"] == {"same": -1, "opposite": 1, "flat": 0}
    assert v["net_after_best"] == 0
