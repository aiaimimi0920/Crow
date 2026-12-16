"""Check exact subsampling against enumerated opponent sets."""

from itertools import combinations

import pytest

from scripts.analysis.city_resale_leaderdepth import acceptable, action, sweep


def test_independent_eligible_rivals_and_ties():
    points = {"a": (1005, 8), "b": (1004, 6), "c": (1008, 5), "d": (1003, 20)}
    assert action("a", points, {"a", "c"}) == (["b"], "PRFS")
    assert action("a", points, {"a", "b"}) == (["b"], "PRF")
    points["c"] = (1008, 6)
    assert action("a", points, {"a", "b"}) == (["b", "c"], "RF")


def test_enumerate_without_replacement():
    tape = [
        {"truth": t, "blocked_by": b, "error_delta": e}
        for t, b, e in [(1, "", 2), (-1, "b", 1), (1, "ab", -3), (-1, "abc", 4)]
    ]
    z = sweep(tape, 10, 3)
    assert [r["net"] for r in z["limits"]] == [0, 1, 0, 1, 0]
    for i, r in enumerate(z["random"]):
        draws = list(combinations("abc", i))
        events = [e for d in draws for e in tape if set(d).isdisjoint(e["blocked_by"])]
        assert r["net"] == pytest.approx(sum(e["truth"] for e in events) / len(draws))
        assert r["mae_delta_pp"] == pytest.approx(
            sum(e["error_delta"] for e in events) / len(draws) / 10
        )


def test_strict_gain_and_capped_pool():
    cuts = sweep([{"truth": 1, "blocked_by": "a", "error_delta": -1}], 2, 1)["limits"]
    assert acceptable(cuts, 0, "primary")
    assert not acceptable(cuts, 0, "joint")
    assert acceptable(cuts, 99, "market16")
    assert not acceptable(cuts, -1, "external")
