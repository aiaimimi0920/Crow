from fractions import Fraction
from itertools import combinations

import numpy as np
import pytest

from scripts.analysis.city_resale_slotdepth import attribution, measure, weights


@pytest.mark.parametrize("d", [2, 3, 4, 5])
def test_exact_ties_agree_with_enumeration(d):
    vals = dict(zip("abcde", [0, 0, 1, 1, 2], strict=True))
    subsets = list(combinations(vals, d))
    want = dict.fromkeys(vals, Fraction(0))
    for pool in subsets:
        low = min(vals[k] for k in pool)
        members = [k for k in pool if vals[k] == low]
        for k in members:
            want[k] += Fraction(1, len(subsets) * len(members))
    assert weights(vals, d) == want


def test_invalid_or_uniform_depth():
    with pytest.raises(ValueError, match="invalid"):
        weights({"a": 1}, 2)
    assert set(weights(dict.fromkeys(range(50), 1), 7).values()) == {Fraction(1, 50)}


def test_flat_outcome_has_no_directional_gain():
    cells = {
        k: {
            "rank": dict.fromkeys("PJB", 0),
            "observed_sign": y,
            "observed_pct": y,
            "forecast_sign": {"A": -1, "J": 1},
            "forecast_pct": {"A": -1, "J": 2},
        }
        for k, y in zip("abc", (-1, 0, 1), strict=True)
    }
    assert measure(cells, "abc", 2)["P"] == pytest.approx([1 / 3, 1 / 3, 0, -1])
    assert measure({}, [], 0)["U"] == [0] * 4


def test_attribution_separates_calendar_from_selection():
    def pool(full, matched, u):
        return {"full": {"P": [full]}, "matched": {"P": [matched], "U": [u]}}

    w = {"depth": 2, "joint": pool(1, 0.6, 0.3), "market16": pool(0.5, 0.5, 0.4)}
    np.testing.assert_allclose(attribution(w), [0, -0.1, 0.4, 0.2])
    w.update(depth=0, market16=pool(0, 0, 0))
    np.testing.assert_allclose(attribution(w), [1, 0, 0, 0])
