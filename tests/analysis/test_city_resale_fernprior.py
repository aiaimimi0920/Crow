import numpy as np
import pytest

from scripts.analysis.city_resale_fernprior import action, divide, estimate


def test_neutral_prior_with_no_overlap_cannot_flip():
    cache = {t: [("x", [False] * 9, 1, 0)] for t in range(13)}
    v = estimate(cache, [True] * 9, True)
    assert v["pooled"] is None and v["neutral"] == [0.5, 0.5]
    assert not action(v)
    assert action(estimate(cache, [False] * 9, True)) == "PBC"


def test_two_orders_split_the_interaction_symmetrically():
    old = np.array([[12, 5, 7], [2, 1, 2], [3, 1, 2]], dtype=float)
    new = old + np.array([[1, 1, 1], [1, 1, 1], [0, 0, 0]])
    v = divide(old, new)
    a, b, c, d = v["grid"]
    assert v["prior"] + v["leaf"] == pytest.approx(d - a)
    assert v["leaf"] == pytest.approx(((d - b) + (c - a)) / 2)
    assert divide(new, old)["prior"] == pytest.approx(-v["prior"])
