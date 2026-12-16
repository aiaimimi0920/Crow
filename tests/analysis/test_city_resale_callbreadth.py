import numpy as np
import pytest

from scripts.analysis.city_resale_callbreadth import breadth, decide, partition


def cell(a, p):
    return {"forecast_sign": {"A": a}, "ticks": (1000 + p, 1000)}


def test_precompute_held_group_exclusion_with_ties_and_flat_prices():
    rows = {
        k: cell(a, p)
        for k, a, p in [
            ("x", -1, 1),
            ("y", -1, 1),
            ("a", 1, -1),
            ("b", 1, 0),
            ("c", 0, -1),
            ("d", -1, -1),
        ]
    }
    ids = {k: int(k in "xy") for k in rows}
    r = breadth(rows, ids)
    assert r[1] == (0.25, 0.25, -0.75)
    assert r[0] == (-1, -1, 1)
    rows["y"] = cell(1, -1)
    assert breadth(rows, ids)[1] == r[1]
    with pytest.raises(ValueError, match="no other"):
        breadth({"x": rows["x"]}, ids)


def test_half_not_over_and_signed_crossing_not_interchangeable_with_price():
    c = {**cell(-1, 1), "forecast_pct": {"N": 1, "A": -1, "B": -1, "D": 1}}
    x = [1, 0, 0, 0, 0, 0, 0.5, 0.25, -0.5]
    model = {
        "C": np.array([0.5] + [0] * 5),
        "B": np.array([0.5] + [0] * 6 + [1]),
        "H": np.array([0.5] + [0] * 6 + [1]),
    }
    out, p = decide(c, model, x)
    assert p == {"C": 0.5, "B": 0.75, "H": 0}
    assert out["B"] == out["L"] == 0.5
    assert out["R"] == out["C"] == out["H"] == -1


def test_retraction_reports_original_not_negated_gain():
    rows = []
    for r, b, y in ((1, 1, 1), (1, -1, -1), (-1, 1, -1)):
        rows.append(
            {
                **cell(-1, 1),
                "forecast_sign": {"A": -1, "B": b, "R": r},
                "observed_sign": y,
                "breadth": (0.1, 0, -0.1),
                "odds": {"B": 0.5, "C": 0.25},
            }
        )
    a = partition(rows)
    assert {k: v["net"] for k, v in a["actions"].items()} == {
        "kept": 1,
        "removed": -1,
        "added": -1,
    }
    assert a["conflict"]["1,0"]["B"] == 1.5
    assert all(
        type(v[k]) is int for v in a["actions"].values() for k in ("right", "wrong")
    )
