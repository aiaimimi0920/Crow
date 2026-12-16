import pytest

from scripts.analysis.city_resale_dualorigin import combine, match


@pytest.mark.parametrize(
    "a,old,tag,arm",
    [
        (-2, {"N": 1, "B": -2}, "both", "Y"),
        (-2, {"N": -2, "B": -2}, "fund", "P"),
        (1, {"N": 1, "B": -2}, "price", "H"),
    ],
)
def test_one_action_per_origin(a, old, tag, arm):
    p, t = combine(1, a, old, -2)
    assert t == tag and p["B"] == p[arm] < 0 and p["R"] == -1
    assert sum(p[k] < 0 for k in "YPH") == 1


def test_prevent_carry_of_a_different_forecast():
    with pytest.raises(ValueError, match="unmatched"):
        combine(1, 1, {"N": 1, "B": -2}, -3)
    assert combine(0, 0, {"N": 1, "B": -2}, -2)[1] is None


def test_pair_by_name_and_origin_not_position():
    def row(n, y=1):
        return {"forecast_pct": {"N": n}, "observed_sign": y}

    main = [{"origin": "a", "cities": {"x": row(1), "y": row(-1)}}]
    other = [{"origin": "a", "cities": {"y": row(1), "x": row(-1)}}]
    result = match({("a", "x"), ("a", "y")}, {("a", "x")}, main, other)
    assert result["opposite"] == {"main": -1, "simple": 1, "n": 1}
    assert result["main_catchup"]["main"] == 1
    other[0]["cities"]["x"] = row(-1, -1)
    with pytest.raises(ValueError, match="different"):
        match(set(), set(), main, other)
