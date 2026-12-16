import pytest

from scripts.analysis.city_resale_pathsize import allocate, compare


def test_ties_share_the_assigned_mass_not_their_own_risk():
    calls = {"a": 1, "b": 1, "c": 2}
    risk = {k: {"d": 0.2, "P": v} for k, v in zip(calls, (0.1, 0.5, 0.3), strict=True)}
    v = allocate(calls, risk)
    assert v["a"][0]["D"] == v["b"][0]["D"] == 0.4
    assert v["c"][0]["D"] == 0.1
    assert v["c"][1]["P"] == pytest.approx(1.1)
    assert v["a"][0]["C"] == pytest.approx(0.3)
    risk["a"]["d"] = 0.3
    with pytest.raises(ValueError, match="unmatched"):
        allocate(calls, risk)


def test_direction_guard_and_pair_credit():
    raw = {k: {"scores": {"d": 0.4, "P": 0.3}} for k in "xy"}
    w = {
        "cities": {
            k: {"forecast_pct": {"A": a}, "observed_sign": y, "observed_pct": y}
            for k, a, y in (("x", 1, -1), ("y", 2, 0))
        }
    }
    selected, _, pairs = compare(w, ["x", "y"], raw)
    assert pairs == [(0.5, 1)]
    assert compare(w, ["x"], raw)[0]["x"] == selected["x"]
    raw["y"]["scores"]["P"] = 0.7
    with pytest.raises(ValueError, match="magnitude"):
        compare(w, ["x", "y"], raw)
