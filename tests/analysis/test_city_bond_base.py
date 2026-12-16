import pytest

from scripts.analysis.run_city_bond_base import cross


@pytest.mark.parametrize(
    ("b", "c", "d", "keep", "rolled"),
    [
        (12, 13, 11, True, True),
        (14, 13, 11, True, False),
        (12, 13, 9, False, True),
        (14, 13, 10, False, False),
    ],
)
@pytest.mark.parametrize("side", [-1, 1])
def test_price_and_base_are_distinct_counterfactuals(b, c, d, keep, rolled, side):
    def pair(x):
        return 20 + side * x, 20 + side * x

    out = cross(
        pair(10), pair(b), pair(c), pair(d), {"B": side, "delay": 0, "daily": side}
    )
    assert out["cross"] == f"price_{int(keep)}_base_{int(rolled)}"
    v = out["votes"]
    assert v["B"] == v["daily"] == side * keep
    assert v["M"] + v["B"] == v["A"] == side
    assert v["W"] == side * keep * rolled


def test_reject_spurious_withdrawal():
    with pytest.raises(ValueError, match="withdrawal"):
        cross((1, 1), (3, 3), (2, 2), (4, 4), {"B": 1, "delay": 1, "daily": 1})
