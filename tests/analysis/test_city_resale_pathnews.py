import numpy as np
import pytest

from scripts.analysis.city_resale_pathnews import change, estimate, paired


def test_missing_endpoint_or_unchanged_credit_is_not_a_signal():
    a = {"month": "2021-12", "value": -1}
    b = {"month": "2022-01", "value": 1}
    assert change(a, b) == 1
    assert change(a, a) == change(a, dict(b, value=-1)) == 0
    assert change(dict(a, value=None), b) == change(a, dict(b, value=None)) == 0
    with pytest.raises(ValueError, match="regressed"):
        change(b, a)
    with pytest.raises(ValueError, match="same report"):
        change(a, dict(a, value=0))


def test_matched_city_and_direction_only():
    old = {"x": (1, 1), "y": (-1, 0), "z": (1, 0)}
    new = {"x": (1, -1), "y": (1, 1), "z": (1, 1)}
    a, b = (old, {"x": 0}), (new, {"x": 1})
    stats = paired(a, b, {"x", "y"}, [0, -1])
    np.testing.assert_array_equal(stats, np.outer([-1, 0, 1], [-1, 0, 1, 1]))
    assert not paired(a, b, {"y"}, [1, 1]).any()


def test_absent_or_switched_direction_disables_correction():
    row = ["", 0.1, 0.9, 0.5]
    for h in (None, -1, 1):
        result = estimate(row, h, 1, [-1, 0], np.array([3, 0.4, 1]))
        assert result["actions"] == ("PC" if h == 1 else "")
        assert result["scores"]["D"] == 0.5
