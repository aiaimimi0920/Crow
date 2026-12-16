from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_resale_pathrank import (
    fit,
    inputs,
    mature,
    predict,
    ranks,
    sufficient,
)


def test_tied_midrank_and_sign_symmetry():
    assert ranks([2, 4, 4, 6]) == [-0.375, 0, 0, 0.375]
    ticks = {"a": (1000, 1000, 1001), "b": (1000, 1000, 999)}
    for h in (1, -1):
        x = inputs(
            {k: (h,) for k in ticks},
            {"a": h, "b": 2 * h},
            ticks,
            {"joint": ["a", "b"], "market16": []},
        )
        assert x["a"][:2] == (h, 1)
        np.testing.assert_array_equal(x["a"][2], [0.25, -0.25 * h, -0.25 * h])
        np.testing.assert_array_equal(x["b"][2], -x["a"][2])


def test_no_peers_cannot_introduce_a_rank_effect():
    x = {"a": (1, 1, np.ones(3)), "b": (-1, 0, np.zeros(3))}
    v = predict(
        (0.3, np.array([0.5, 0.1, 0.1]), {k: np.ones(3) for k in "BCP"}), x, "a", {"b"}
    )
    assert v["actions"] == "" and v["scores"]["P"] == 0.5


def test_same_month_outcome_shocks_drop_out_and_target_is_excluded():
    x = {k: (1, 1, np.full(3, i)) for i, k in enumerate("abc")}
    a = sufficient(x, {"a": 0, "b": 1, "c": 1}, {"a", "b"})
    b = sufficient(x, {"a": 0, "b": 1, "c": 0}, {"a", "b"})
    np.testing.assert_array_equal(a, b)
    shock = sufficient(x, {"a": 1, "b": 1}, {"a", "b"})
    np.testing.assert_array_equal(shock[1, :, 3], 0)
    with pytest.raises(ValueError, match="incomplete"):
        fit([a] * 35)
    assert fit([a] * 36)[0] == 0.5


def test_unmatured_origin_rejected_before_price_lookup():
    with pytest.raises(ValueError, match="unavailable"):
        mature(
            {"origin": "2024-01-12"}, {}, set(), {}, date(2024, 7, 1), date(2024, 8, 12)
        )
