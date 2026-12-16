import pytest

from scripts.analysis.run_city_buyer_funds import advance_gate, decide, latest, strength

ROW = {
    "deposit_yoy_tenths": 2,
    "mortgage_yoy_tenths": 0,
    "climate_hundredths": 9500,
    "observation_month": "2025-11",
    "public_by_day": "2025-12-15",
}


def test_latest_no_same_day_stale_or_fallback():
    new = {
        **ROW,
        "observation_month": "2025-12",
        "public_by_day": "2026-01-19",
        "climate_hundredths": None,
    }
    assert latest([ROW, new], "2026-01-12", "2026-01-19") == ROW
    assert latest([ROW, new], "2026-01-12", "2026-01-20") == new
    assert latest([ROW, new], "2026-03-12", "2026-03-12") is None


def test_strict_spread_and_climate():
    assert strength(None) == 0
    assert strength(ROW) == 3
    for v in (None, 0, -1):
        assert strength({**ROW, "deposit_yoy_tenths": v}) == 0
    for v in (None, 1, 2):
        assert strength({**ROW, "mortgage_yoy_tenths": v}) == 1
    for v in (None, 9499):
        assert strength({**ROW, "climate_hundredths": v}) == 2


def test_no_overwriting_price_changes_or_rebound():
    f = dict.fromkeys("UQTDZB", -2)

    def call(local=100.1, row=ROW):
        p = decide(f, -2, local, row)["forecast_pct"]
        return [p[k] for k in "BMNX"]

    assert call() == [1, 1, -2, -2]
    assert call(row={**ROW, "climate_hundredths": None}) == [-2, 1, -2, -2]
    assert call(100) == [-2] * 4
    f["D"] = 2
    assert call() == [-2] * 4
    with pytest.raises(ValueError):
        decide(f, 1, 100, ROW)
    p = decide(dict.fromkeys(f, 2), -1, 100.1, ROW)["forecast_pct"]
    assert [p[k] for k in "BMNX"] == [-1, -1, -1, 2]


def test_gate_rejects_lost_side_even_with_more_hits():
    score = {"hits": 11, "directional_n": 20, "balanced": 0.7, "mae_pp": 1.3}
    g: dict = {
        "scores": {"B": dict(score), "N": dict(score)},
        "by_truth": {s: {"B-N": {"net": 0}} for s in ("1", "-1")},
    }
    assert advance_gate(g, "revision") and not advance_gate(g, "initial")
    g["scores"]["B"]["hits"] += 1
    assert advance_gate(g, "initial")
    g["by_truth"]["-1"]["B-N"]["net"] = -1
    assert not advance_gate(g, "initial")
