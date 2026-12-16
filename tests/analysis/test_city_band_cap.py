from scripts.analysis.run_city_band_cap import capped, ceiling


def test_exclude_entire_target_group_and_keep_zero():
    groups = dict(enumerate("aabbcd"))
    assert ceiling(dict(enumerate([100, 100, -1, 0, 3, 5])), groups, "a") == 2


def test_never_shrink_or_flip_strong_forecast():
    p = {"N": -0.75, "I": -2, "B": -1.125, "M": -1.125, "W": -0.75}
    out = capped(p, 0.9)["forecast_pct"]
    assert out["B"] == out["M"] == -0.9 and out["W"] == -0.75
    assert out["A"] == -1 and out["H"] == -1.125
    assert not capped(p, 0.75)["roll"]
    assert capped(p, 0)["forecast_pct"]["B"] == -0.75
    assert capped(p, 3)["forecast_pct"]["B"] == -1.125
