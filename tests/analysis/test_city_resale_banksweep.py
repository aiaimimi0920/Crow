"""Overlapping half-years and ties on each comparison axis."""

from scripts.analysis.city_resale_banksweep import UNIT, decide, distance


def test_discovery_overlap():
    assert distance("2018-03-12") == 5
    assert distance("2019-02-12") == 6
    assert distance("2021-06-12") == 0
    assert distance("2020-12-12") == 6
    assert distance("2021-11-12") == 5


def test_sweep_requires_both_sides_and_counts_ties():
    p = {"P": UNIT // 2, "D": UNIT // 2, "C": UNIT // 2}
    peers = {"x": ["LH", True], "y": ["LH", False]}
    pool = {"x": 2, "k": 1, "y": 1}
    q = decide(p, peers, pool, "k")
    assert q["actions"] == "PBC" and q["price_ties"] == 1
    assert decide(p, peers, pool | {"z": 3}, "k")["actions"] == "PB"
    assert (
        decide({"P": UNIT, "D": 0, "C": UNIT}, {"y": ["LH", False]}, pool, "k")[
            "actions"
        ]
        == "B"
    )
    assert (
        decide(
            {"P": 0, "D": 0, "C": UNIT // 2},
            {"x": ["HL", True], "y": ["HL", False]},
            pool,
            "k",
        )["actions"]
        == "D"
    )
