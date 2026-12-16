from collections import defaultdict

import pytest

from scripts.analysis.city_resale_unionrange import calibrate, profile, update


def test_quarter_order_and_rounding():
    assert profile(-0.3, [999] * 3 + [1000] * 3) == (1, 2)
    assert profile(1, [1000] * 3 + [1001] * 3) == (2, 1)
    assert profile(-3, [999] * 6) == (3, 3)
    assert profile(0, [1000] * 6) is None
    with pytest.raises(ValueError, match="two quarters"):
        profile(1, [1000] * 3)


def test_one_median_per_month_excludes_destination_group():
    def row(y, s):
        return {"forecast_sign": {"A": s}, "observed_pct": y, "profile": (1, 2)}

    hist = defaultdict(list)
    update(
        hist,
        {"a": row(-3, -1), "b": row(-1, 1), "c": row(400, 1)},
        {"a": "x", "b": "x", "c": "z"},
        {"x"},
    )
    assert hist == {(1, 2): [1], (None, 2): [1], (1, None): [1]}


def test_cold_start_and_negative_alignment():
    h = {(1, None): [2] * 35, (1, 1): [-2] * 24}
    assert calibrate(-0.4, (1, 1), h)[0]["B"] == -0.4
    h[1, None].append(2)
    p, c = calibrate(-0.4, (1, 1), h)
    assert c == (36, 24, 0) and p["B"] == -0.4 and p["C"] == p["P"] == -2


def test_partial_pooling_does_not_change_sign():
    p, c = calibrate(-0.4, (1, 3), {(1, None): [1] * 36, (1, 3): [3] * 12})
    assert c == (36, 12, 0)
    assert p["R"] == p["B"] == -2 and p["H"] == -1.2 and p["P"] == -1
