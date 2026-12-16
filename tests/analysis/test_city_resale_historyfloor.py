from itertools import combinations

import numpy as np
import pytest

from scripts.analysis.city_resale_historyfloor import (
    block_limit,
    disjoint_after_city,
    eligible,
    limits,
    packing,
    panel,
)


@pytest.mark.parametrize(
    ("actual", "pred", "side", "pct", "expected"),
    [
        (0, -1, 0, 0, False),
        (1, 0, 0, 2, False),
        (-1, 1, 1, -2, False),
        (-1, 1, 0, -1, True),
        (1, -1, 1, 0.999999, False),
    ],
)
def test_scope(actual, pred, side, pct, expected):
    assert (
        eligible(
            {
                "forecast_sign": {"J": pred},
                "observed_sign": actual,
                "observed_pct": pct,
            },
            side,
            1,
        )
        == expected
    )


def test_packing_is_exact():
    assert packing([0, 5, 6, 11, 12]) == [0, 6, 12]
    rng = np.random.default_rng(42)
    for _ in range(50):
        mask = rng.random((16, 3)) < 0.08
        possible = any(
            all(
                city == k or a <= i + 6 and a > i or b <= i + 6 and b > i
                for i, city in zip(*np.nonzero(mask), strict=True)
            )
            for a, b in combinations(range(1, 22), 2)
            for k in range(3)
        )
        assert possible == (disjoint_after_city(mask) <= 2)


def test_exact_interpolation():
    for zeros in [99, 100, 101]:
        x = np.array([-1] * zeros + [13] * (4000 - zeros))
        assert (block_limit(x) == 13) == (np.quantile((x >= 0).astype(int), 0.025) > 0)
    with pytest.raises(ValueError):
        block_limit([1])


def test_boundary_different_years():
    days = [f"{2014 + i // 12}-{1 + i % 12:02d}-12" for i in range(48)]
    mask: np.ndarray = np.zeros((48, 2), dtype=bool)
    mask[[5, 17, 29, 41]] = True
    q = limits(days, mask, {"12": np.ones((4000, 48))})
    assert q["latest"] == "2015-06"
    assert q["snapshots"]["2015-07"]["years"] == 2
    mask[:, 0] = False
    assert limits(days, mask, {"12": np.ones((4000, 48))})["latest"] is None


def test_missing_origin():
    with pytest.raises(ValueError, match="discontinuous"):
        panel([{"origin": "2014-01-12"}, {"origin": "2014-03-12"}], ["x", "y"])
