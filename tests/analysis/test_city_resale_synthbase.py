"""Complementary baskets share tied seats; unobserved markets are not contractions."""

import pytest

from scripts.analysis.city_resale_synthbase import basket, choose, split, summarize
from scripts.analysis.city_resale_synthgap import features


def test_equal_distances_and_own_fold():
    groups = [list(range(i, i + 16)) for i in (0, 16, 32)]
    ticks = dict.fromkeys(range(48), [1000] * 39)
    w = split(1, groups, ticks)
    assert set(w["near"]) == set(w["far"]) == set(range(16, 48))
    assert set(w["near"].values()) == {6}
    assert set(w["far"].values()) == {10}


def test_mixed_ties_preserve_total_seats():
    groups = [list(range(i, i + 16)) for i in (0, 16, 32)]
    ticks = {i: [1000 + i] * 39 for i in range(48)}
    ticks[22] = ticks[21]
    ticks[38] = ticks[39] = ticks[37]
    x = split(0, groups, ticks)
    assert x["near"][21] == 3 and x["near"][38] == 2
    assert all(x["near"].get(i, 0) + x["far"].get(i, 0) == 6 for i in range(16, 48))


def test_volume_and_momentum_contrasts():
    items = {k: {"M": -1, "stress": 1, "held": True} for k in ("near", "far")}
    assert choose(items, {}, True) == ("missing", "BCD")
    assert choose(items, {"a": False}, False) == ("other", "BC")
    assert choose(items, {"a": True}, False) == ("expanding", "PBC")
    with pytest.raises(ValueError):
        choose(items, {"a": 1}, False)
    items["near"] = {"M": -1, "stress": 0, "held": True}
    assert choose(items, {"a": True}, True) == ("expanding", "D")


def test_positive_but_fading_and_empty_sample():
    ticks = {0: [1010, 1010, 1005], 1: [1000] * 3}
    values = {i: features(x, -1) for i, x in ticks.items()}
    assert not basket(0, {1: 1}, ticks, values)["held"]
    assert summarize([])["near"]["monthly"] == []
