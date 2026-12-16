"""Boundary cases for partially observed ordinal indicators."""

from scripts.analysis.city_resale_openingedge import bounds, decide


def test_three_missing_still_identify_median():
    q = bounds(["222"], ["211"] * 4 + ["---"] * 3)
    assert q == {"last": 4, "edge": True, "certain": True, "possible": True}
    assert decide({"actions": "P"}, q)["actions"] == "PBCD"


def test_identification_is_not_imputation():
    q = bounds(["222"], ["211"] * 3 + ["---"] * 4)
    assert not q["edge"] and not q["certain"] and q["possible"]
    assert decide({"actions": "P"}, q)["actions"] == "D"
    assert bounds(["2-2"], ["211"] * 7) is None
    assert not bounds(["100"], ["000"] * 7)["possible"]


def test_last_day_and_week_differ_both_ways():
    assert (
        decide({"actions": "P"}, bounds(["222"], ["222"] * 4 + ["200"] * 3))["actions"]
        == "PB"
    )
    assert (
        decide({"actions": "P"}, bounds(["222"], ["200"] * 5 + ["222"] * 2))["actions"]
        == "CD"
    )
