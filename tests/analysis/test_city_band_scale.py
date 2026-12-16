from scripts.analysis.run_city_band_scale import robust, scale


def test_scale_only_with_agreement_and_fixed_majority():
    votes = {"outside": 4, "B": 3, "total": 2}
    out = scale(-2, -1, votes)
    assert set(out["forecast_sign"].values()) == {-1}
    assert out["forecast_pct"] == {
        "N": -2,
        "I": -1,
        "B": -3,
        "M": -3,
        "A": -4,
        "W": -2,
        "H": -1,
    }
    assert not scale(0, 1, votes)["roll"]
    assert not scale(-1, 1, votes)["roll"]
    assert not scale(1, 1, {**votes, "B": 2})["roll"]


def test_best_years_and_connected_windows_use_amplitude_not_hits():
    windows = []
    for i in range(36):
        v = scale(
            2, 1, {"outside": 4, "B": 3 if i in (0, 5, 10, 16, 24) else 0, "total": 2}
        )
        v.update(observed_pct=4, observed_sign=1)
        windows.append(
            {"origin": f"{2018 + i // 12}-{i % 12 + 1:02}-12", "cities": {"a": v}}
        )
    s = robust(windows)
    assert s["first"]["n"] == 3 and s["first"]["mae_delta_pp"] == -1
    assert s["drop_two"] == -1 and s["drop_year_window"] == -2
