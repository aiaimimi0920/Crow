"""Matched combinations, clocks and direction must not use a realized outcome."""

import numpy as np
import pytest

from scripts.analysis.city_resale_placecontrol import (
    decision,
    losses,
    province,
    replacements,
)


def test_two_strata_and_no_duplicate():
    calls = dict(zip("abcdefgh", [1, 2, 3, 5, 7, 9, 11, 0], strict=True))
    types = {k: k in "bg" for k in calls}
    assert sorted(replacements(calls, "abcd", "bcd", types)) == [27]
    with pytest.raises(ValueError, match="insufficient"):
        replacements(calls, "abcde", "bcd", types)


def test_mean_loss_is_not_loss_of_average():
    assert losses(-1, -1, [-1, -1, -1, np.array([-3, 1])]) == [0, 0, 0, 0, 1]


def test_crossing_needs_local_confirmation():
    assert decision(1, -1, 1, 999)["actions"] == "PB"
    assert decision(1, -1, -2, 999)["actions"] == "BCD"
    assert decision(-1, -1, 1, 1001)["actions"] == "C"
    assert not decision(1, -1, 1, 1000)["actions"]


def test_cancel_whole_province():
    calls = {"a": 1, "b": -3}
    groups = {"a": (True, True), "b": (False, False)}
    rows, _ = province(
        "ab",
        calls,
        groups,
        dict.fromkeys(calls, 999),
        {k: {"local": 0} for k in calls},
    )
    assert all(r["cancelled"] and r["away"] == calls[k] for k, r in rows.items())
