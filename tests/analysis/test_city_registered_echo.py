import pytest

from scripts.analysis.run_city_registered_echo import decide, panel


def test_supporting_activity_does_not_replace_a_longer_trend() -> None:
    v = {"status": "ok", "steady": 1, "net": 1, "lag": 2}
    path = [995] * 3 + [1001] * 3
    r = decide(2, 1, path, v, 1)["forecast_pct"]
    assert r["B"] == r["W"] == r["cancel_up"] == -1
    assert r["matched"] == r["not_older"] == 2
    assert r["H"] == 1
    r = decide(2, 1, [999] * 3 + [1005] * 3, v, 2)["forecast_pct"]
    assert r["W"] == -1 and r["B"] == r["M"] == 2
    assert not decide(2, -1, path, v, 1)["flip"]
    with pytest.raises(ValueError, match="partial"):
        decide(2, 1, path[:-1], v, 1)


def test_missing_or_dissenting_volume_and_symmetry() -> None:
    path = [1006] * 3 + [999] * 3
    r = decide(-2, -1, path, {"status": "gap"}, 2)["forecast_pct"]
    assert r["price_only"] == 1 and r["M"] == r["B"] == -2
    v = {"status": "ok", "lag": 1, "net": -1, "steady": 0}
    r = decide(-2, -1, path, v, 2)["forecast_pct"]
    assert r["M"] == r["A"] == 1 and r["B"] == -2
    r = decide(-2, -1, path, {**v, "steady": -1}, 2)["forecast_pct"]
    assert r["B"] == r["not_older"] == 1
    assert r["matched"] == r["cancel_up"] == -2


def test_no_gap_overlap_or_update_leak_in_both_clocks() -> None:
    ws: list[dict] = [
        {
            "origin": f"2020-0{i}-12",
            "issued_on": f"2020-0{i}-17",
            "cities": {
                "广州": {
                    "forecast_pct": {"I": -1, "N": 1},
                    "ticks": list(range(990 + i, 994 + i)),
                    "observed_pct": 0,
                    "observed_sign": 0,
                }
            },
        }
        for i in range(1, 6)
    ]
    for stage, index in (("I", 3), ("N", 2)):
        out = panel(ws, ws, {}, stage)
        assert not out[index - 1]["cities"]["广州"]["ticks"]
        assert out[index]["cities"]["广州"]["ticks"] == list(range(991, 997))
    ws[-1]["cities"]["广州"]["ticks"][-1] = 2000
    del ws[-1]["cities"]["广州"]["forecast_pct"]["N"]
    assert panel(ws, ws, {}, "I")[-1]["cities"]["广州"]["ticks"] == list(
        range(992, 998)
    )
