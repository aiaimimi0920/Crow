import pytest

from scripts.analysis.city_resale_peakslide import ceiling, decide, trajectory


def test_strict_boundary_and_nominal():
    x = trajectory([1002] * 3 + [1001] * 3)
    assert x["E"] and not x["P"] and x["start"][0] == x["end"][2]
    with pytest.raises(ValueError):
        trajectory([1000] * 5)


def test_latest_alone_does_not_make_slow_quarter():
    x = trajectory([1003] * 3 + [1008, 1008, 1000])
    assert x["B"] and not x["A"] and not x["P"]
    y = trajectory([1003] * 3 + [999, 999, 1003])
    assert y["A"] and not y["B"] and not y["P"]


def test_no_peak_in_flat_quarter():
    x = trajectory([1000] * 3 + [990] * 3)
    assert not any(x[a] for a in "PABE")


def test_exclude_self_from_both_majorities():
    data = {
        i: trajectory([p] * 3 + [1000] * 3) for i, p in enumerate([1005, 1003, 1000])
    }
    flags, z = decide(data, data, 0)
    assert flags == "PABCEWD" and z["broad"] == 1 and z["leader"] == 2
    assert "F" in decide(data, [1], 0)[0]
    assert "W" not in decide(data, data, 1)[0]


def cell(h, act):
    return {
        "forecast_sign": {"J": 1, "P": -1 if act else 1, "D": -1},
        "observed_sign": h,
    }


def test_best_selection_respects_quota_and_flat_truth():
    w = {"cities": {"a": cell(-1, False), "b": cell(1, True), "c": cell(0, True)}}
    z = ceiling([w], "P")
    assert z["best_cities"] == 1 and z["best_timing"] == 0 and z["expected"] == 0


def test_reselect_months_after_removing_city():
    seq = [
        {"cities": {"a": cell(-1, True), "b": cell(-1 if i % 6 == 0 else 1, True)}}
        for i in range(13)
    ]
    z = ceiling(seq, "P")
    assert z["best_timing"] == 6 and z["timing_two_months"] == 2
    assert z["timing_also_one_city"] == 1


def test_reject_outside_pool():
    c = cell(1, True)
    c["forecast_sign"]["D"] = 1
    with pytest.raises(ValueError):
        ceiling([{"cities": {"a": c}}], "P")
