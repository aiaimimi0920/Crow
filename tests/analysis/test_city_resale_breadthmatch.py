import pytest

from scripts.analysis.city_resale_breadthmatch import (
    mismatch,
    nearest,
    predict,
    ranking,
    signal,
)


def test_nearest_keeps_all_boundary_ties():
    assert nearest([0] * 11 + [1, -1, 2], 0) == list(range(13))


@pytest.mark.parametrize("h", [-1, 1])
def test_directional_rounding_and_majority(h):
    values = [1000 - h] * 12 + [1000 + 2 * h] * 24
    past = [h] * 12 + [-h] * 24
    assert signal(values, past, h, h, h)["flags"] == "PABD"
    assert signal(values, past, 0, h, h)["flags"] == "D"
    assert mismatch([1000, 1000, 1000 - h], h) == (1, 3, False)


def test_other_city_in_target_province_cannot_move_market():
    panel = [{"a": 999, "b": 998, "c": 1001} for _ in range(37)]
    p = {"a": "X", "b": "X", "c": "Y"}
    v = predict(panel, {"a": 1, "b": -1, "c": 1}, p)["a"]
    assert v["flags"] == "PABCD"
    for row in panel:
        row["b"] = 1001
    assert predict(panel, {"a": 1, "b": 1, "c": 1}, p)["a"] == v


def test_monthly_ranking_handles_ties_and_flat():
    def row(y, r):
        return {"forecast_pct": {"J": r}, "forecast_sign": {"J": 1}, "observed_sign": y}

    info = {"majority": True, "near": 1, "months": 12, "full": 2}
    w = {
        "cities": {"a": row(1, 2), "b": row(-1, 1), "c": row(0, 1)},
        "breadth": dict.fromkeys("abc", info),
    }
    z = ranking([w], "abc")
    assert z["pairs"] == 1
    assert z["size"] == [1, 1] and z["near"] == [0.5, 0.5]
