from datetime import date

import pytest

from scripts.analysis.city_resale_flatrelay import predict, replay, stress


def test_two_separate_cohorts_are_not_the_same_as_a_complete_path():
    x = {"a": (1, 0, 0), "b": (0, 0, -1), "c": (1, 1, 1), "x": (1, 0, -1)}
    pools = ("ax", "bc")
    f, e = predict(x, "x", 1.5, pools)
    assert e["total"]["through"] == 0 and e["total"]["end"] == 0
    assert f["P"] == f["F"] == f["S"] == f["B"] == -0.75
    assert f["H"] == f["G"] == f["D"] == f["L"] == 1.5
    x["a"] = (1, 0, -1)
    x["b"] = (0, 0, 0)
    down = {k: tuple(-s for s in path) for k, path in x.items()}
    f, e = predict(down, "x", -1.5, pools)
    assert f["H"] == f["P"] == 0.75 and e["total"]["through"] == 1


def test_reverse_traffic_cancels_and_existing_direction_is_required():
    x = {"a": (1, 0, -1), "b": (1, 1, 1), "c": (-1, 0, 1), "x": (0, 0, 0)}
    pools = ("ab", "cx")
    f, e = predict(x, "x", 1, pools)
    # Reverse through-traffic cancels H but uses different edges than P.
    assert f["P"] == -0.5 and f["H"] == 1 and e["total"]["reverse"] == 1
    x["c"] = (0, 1, 1)
    f, e = predict(x, "x", 1, pools)
    assert f["P"] == f["F"] == 1 and e["total"]["first"] == 0
    x["c"] = (0, -1, 0)
    f, e = predict(x, "x", 1, pools)
    assert f["P"] == f["S"] == 1 and e["total"]["second"] == 0
    assert predict(x, "x", 0, pools)[1] is None
    x["x"] = (0, 0, 1)
    assert predict(x, "x", 1, pools)[1] is None
    x.update(c=(1, 0, -1), x=(1, 0, 0))
    assert predict(x, "x", 1, pools)[1] is None
    x["d"] = (1, 1, 1)
    assert predict(x, "x", 1, ("ab", "cdx"))[0]["G"] == -0.5


def test_wrong_vintage_fails_before_prediction():
    cal: dict = {date(2024, j, 1): (date(2024, j + 1, 16), {}) for j in range(1, 5)}
    w = {
        "origin": "2024-05-12",
        "issued_on": "2024-05-12",
        "reference_month": "2024-04",
    }
    with pytest.raises(ValueError, match="price clock"):
        replay([w], cal, 2)


def test_target_overlap_counts_shared_shocks_once():
    cells = [
        {
            "city": "北京",
            "origin": f"2023-{j:02d}-12",
            "evidence": {"local": 0, "total": {"through": 0}},
            "forecast_sign": {"P": -1, "L": 1},
            "forecast_pct": {"P": -0.5, "L": 1},
            "observed_pct": -2,
            "observed_sign": -1,
        }
        for j in (1, 2, 7)
    ]
    z = stress(cells)
    assert z["without_one"] == 1 and z["spaced"]["net"] == 2
    assert z["without_bj"]["net"] == 0 and z["separate"]["net"] == 3
