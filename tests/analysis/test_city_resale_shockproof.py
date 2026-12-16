from datetime import date
from itertools import combinations

import numpy as np
import pytest

from scripts.analysis.city_resale_shockproof import (
    evidence,
    floor_after_shocks,
    replay,
    sensitivity,
)
from src.analysis.six_month.contracts import add_months


def exhaustive(values):
    n = len(values)
    windows = [set(range(i + 1, i + 7)) for i in range(n)]
    keep = [
        [not block.intersection(pair) for block in windows]
        for length in range(3)
        for pair in combinations(range(1, n + 6), length)
    ]
    return (np.array(keep, dtype=int) @ values).min(axis=0)


def test_union_edges_disjoint_and_overlapping():
    rng = np.random.default_rng(52)
    for n in (*range(20), 45):
        v = rng.integers(-5, 6, size=(n, 12))
        expected = exhaustive(v)
        assert np.array_equal(floor_after_shocks(v.reshape(n, 3, 4)).ravel(), expected)


def cell(truth):
    return {
        "forecast_pct": {"L": 1, "N": -1, "J": -1, "B": 1, "K": -1, "U": 1},
        "forecast_sign": {"L": 1, "N": -1},
        "observed_pct": truth,
        "observed_sign": truth,
    }


def sequence():
    rows = []
    for i in range(23):
        t = add_months(date(2016, 1, 12), i)
        rows.append(
            {
                "origin": str(t),
                "issued_on": str(t),
                "reference_month": str(add_months(t, -2))[:7],
                "target_month": str(add_months(t, 6))[:7],
                "label_ready": str(add_months(t, 7)),
                "cities": {"a": cell(1), "b": cell(-1), "c": cell(-1)},
            }
        )
    return rows


def test_maturity_and_excluded_groups():
    rows = sequence()
    ids = {"a": "wide", "b": "fresh", "c": "external"}

    def choices():
        return replay(rows, ids, {"wide", "fresh"})

    out = choices()
    # At origin 20, targets 0..11 are mature. Two shocks can erase all 12.
    assert out[20]["cities"]["b"]["choice"]["use_L"] == "R"
    assert out[21]["cities"]["b"]["choice"]["use_L"] == "PSRHM"
    assert out[21]["cities"]["c"]["choice"]["use_L"] == ""
    assert out[21]["cities"]["a"]["forecast_pct"]["P"] == -1
    before = out[21]["cities"]["b"]["choice"]
    for i, w in enumerate(rows):
        w["cities"]["b"] = w["cities"]["c"] = cell(1)
        if i >= 13:
            w["cities"]["a"] = cell(-1)
    assert choices()[21]["cities"]["b"]["choice"] == before
    rows[12]["label_ready"] = rows[21]["issued_on"]
    with pytest.raises(ValueError, match="unpublished training label"):
        choices()


def test_city_and_time_deletion_and_gaps():
    rows = sequence()
    z = sensitivity(rows, "L-N")
    assert z["two_months"] == [-23, -46]
    assert z["also_one_city"] == [-46, -92]
    assert z["omitted"] == ["a", "a"]
    del rows[8]
    with pytest.raises(ValueError, match="nonmonthly"):
        list(evidence(rows, {"a": "x", "b": "y", "c": "y"}, {"x", "y"}))
