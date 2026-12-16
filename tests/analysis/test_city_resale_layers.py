from collections import defaultdict
from fractions import Fraction

import pytest

from scripts.analysis.city_resale_layers import decisions, path, recent, settle, weak


def test_decision_round_trip_and_simple_panel():
    p = dict.fromkeys("UQTDZXN", 1)
    p["T"] = -0.5
    assert path(p) == "TD"
    assert path({"U": 1, "N": -0.5}) == "N"
    with pytest.raises(ValueError, match="coverage"):
        path({**p, "D": 0})


def test_newest_nonoverlapping_months_and_one_bad_cluster():
    records = [(i, -1, 3) for i in range(45)]
    assert recent(records, 6) == [Fraction(-1, 3)] * 6
    assert len(recent(records[:12], 6)) == 2
    assert not weak([-1, 0, 0]) and weak([-1, 0, 0], False)
    assert weak([-1, -1, 0])
    assert not weak([-1, -1])


def test_cross_group_training_only():
    h = defaultdict(list)
    c = {"route": "QT", "forecast_sign": {"N": -1}, "observed_sign": 1}
    settle(h, {"k": "1", "z": "2", "q": "3"}, {"1"}, 3, {"cities": {"k": c, "z": c}})
    assert h["2", "T", -1] == h["3", "T", 0] == [(3, -1, 1)]
    assert all(group != "1" and stage == "T" for group, stage, _ in h)


def test_weighted_vs_monthly():
    e = [(0, -1, 1), (6, -1, 1), (12, 5, 10)]
    p = decisions(1, e, [])
    assert p["B"] == -0.5 and p["V"] == p["F"] == 1
