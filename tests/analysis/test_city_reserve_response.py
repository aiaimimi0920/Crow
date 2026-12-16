from scripts.analysis.run_city_reserve_response import shrink, signal


def test_strict_median_and_compounding() -> None:
    p = {"single": True, "both": True, "policy": {"days": ["2015-04-20"]}}
    peers = [[999, 1000, 998]] * 7 + [[1002, 1004, 1001]] * 6
    r = signal(p, [1000, 1000, 998], peers)
    assert r and r["quarter"] and not r["month"] and not r["both"]
    r = signal(p, [998, 1000, 999], peers)
    assert r and not r["quarter"] and r["month"] and not r["both"]
    r = signal(p, [1000, 1000, 999], peers)
    assert r and r["both"]
    v = signal({**p, "both": False}, [1000, 1000, 999], peers)
    assert v and v["loose"] and not v["both"]
    for v in [signal(p, [], peers), signal(p, [1000] * 3, peers[:-1])]:
        assert v and not v["both"] and v["unfiltered"]
    assert signal({**p, "single": False}, [1001] * 3, peers) is None


def test_shrink_uses_full_denominator_and_removes_whole_decision() -> None:
    c = {"warning": {"cut": "a"}, "forecast_pct": {"N": -2, "M": 1}, "observed_pct": 1}
    rows: list[dict] = [
        c,
        c,
        {**c, "warning": {"cut": "b"}, "observed_pct": -4},
        {"forecast_pct": {"N": -2, "M": -2}},
    ]
    assert shrink(rows, "M") == {
        "mae_delta_pp": -0.25,
        "contribution": {"a": -0.5, "b": 0.25},
        "drop_best": 0.25,
    }
