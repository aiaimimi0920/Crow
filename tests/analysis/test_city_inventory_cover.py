import pytest

from scripts.analysis.run_city_inventory_cover import decide


def test_inventory_and_growth_gap_at_boundaries():
    f = dict.fromkeys("UQTDZB", 2)
    old = {**f, "X": 2, "N": 2, "M": -1, "B": -1}

    def call(stock, sales):
        r = {
            "observation_month": "2014-06",
            "unsold_yoy_tenths": stock,
            "residential_yoy_tenths": sales,
        }
        p = decide(f, old, r)["forecast_pct"]
        return [p[k] for k in "BMNX"]

    assert call(-1, 0) == [2, -1, -1, 2]
    assert call(0, 2) == [-1, 2, -1, 2]
    assert call(None, 10) == [-1, -1, -1, 2]
    assert call(-1, 1) == [2, 2, -1, 2]
    old.update(N=-1, M=2)
    assert call(-2, 3) == [-1, -1, -1, 2]
    old.update(M=-1)
    with pytest.raises(ValueError):
        call(-2, 3)


def test_dont_backfill_missing_release_or_change_prior():
    f = dict.fromkeys("UQTDZB", 2)
    old = {**f, "X": 2, "N": 2, "M": -1, "B": -1}
    with pytest.raises(ValueError):
        decide(f, old, None)
    with pytest.raises(ValueError):
        decide(f, {**old, "Q": -1}, None)
    assert decide(f, {**old, "M": 2, "B": 2}, None)["forecast_pct"]["B"] == 2
