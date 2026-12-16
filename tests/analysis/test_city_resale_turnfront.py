import pytest

from scripts.analysis.city_resale_turnfront import compare, pairs, ratios, select


def test_a_higher_central_rate_is_not_necessarily_distinguishable():
    a = ratios([10, 1, 1120, 10], [10, -5, 1000, 10])
    b = ratios([10, 2, 1120, 9], [10, -5, 1000, 9])
    assert a[0] < a[2] < a[1]
    assert compare(a, b, 1) == [0, 1, -1, 1]
    assert compare(a, b, -1) == [0, -1, 1, -1]
    with pytest.raises(ValueError, match="nonpositive"):
        ratios([5, 1, 111, 50], [5, 1, 100, 0])


def test_three_peers_and_two_thirds_required():
    d = {i: (i, i, i, i, i) for i in range(4)}
    assert all(select(d, 2, 1)) and all(select(d, 1, -1))
    assert not any(select(d, 1, 1))
    d.pop(0)
    assert not any(select(d, 3, 1))


def test_pairs_with_equal_month_weight_and_opposite_outcomes():
    def cell(y, level, s=1):
        return {
            "forecast_sign": {"P": s, "D": -s},
            "ordering": [level] * 5,
            "observed_sign": y,
        }

    a = [cell(1, 2), cell(-1, 1), cell(-1, 0), cell(-1, 3, -1)]
    b = [cell(1, 0), cell(-1, 1)]
    rows = [{"origin": t, "cities": dict(enumerate(cs))} for t, cs in enumerate((a, b))]
    q = pairs(rows, "P")["bounds"]
    assert q["months"] == 2 and q["pairs"] == {1: 2, -1: 1} and q["equal_month"] == 0.5
