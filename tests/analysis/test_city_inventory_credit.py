import pytest

from scripts.analysis.run_city_inventory_credit import comparable, decide


def test_credit_only_controls_inventory_veto():
    f = dict.fromkeys("UQTDZB", 2)
    old = {**f, "X": 2, "M": 2, "N": -1}

    def call(old, sign):
        result = decide(f, old, {"sign": sign})
        return [result["forecast_pct"][j] for j in "BMNX"]

    assert call(old, 1) == [2, 2, -1, 2]
    for s in (-1, 0):
        assert call(old, s) == [-1, 2, -1, 2]
    assert call({**old, "B": -1, "N": 2}, 1) == [-1, -1, 2, 2]
    assert call({**old, "B": -1, "M": -1}, 1) == [-1, -1, -1, 2]
    with pytest.raises(ValueError):
        call({**old, "M": -1}, 1)


def test_control_gate_rejects_lost_rises_or_worse_mae():
    score = {"hits": 11, "directional_n": 20, "mae_pp": 1.2}
    g: dict = {
        "scores": {"B": dict(score), "M": dict(score)},
        "by_truth": {s: {"B-M": {"net": 0}} for s in ("1", "-1")},
    }
    assert comparable(g)
    g["scores"]["B"]["mae_pp"] += 0.1
    assert not comparable(g)
    g["scores"]["B"]["mae_pp"] = 1.2
    g["by_truth"]["1"]["B-M"]["net"] = -1
    assert not comparable(g)
