"""Synthetic constraints with known optima, independent of price history."""

from math import log

import numpy as np
import pytest

from scripts.analysis.city_resale_chainbox import close, decide


def test_cycle_invalidates_only_its_city():
    x = np.full((2, 24, 2), 1000)
    x[1, 23, 1] = 1010
    a, b = close(x)
    assert b is None and a[1]["plain"] == 0
    assert a[1]["box"] == pytest.approx([3 * log(0.9995), 3 * log(1.0005)])
    assert a[1]["joint"] == pytest.approx(a[1]["box"])
    assert decide(None, -1, 1002) == ""


def test_annual_constraint_tightens_without_changing_printed_return():
    x = np.full((1, 24, 2), 1000)
    x[0, :, 1] = 1006
    row = close(x)[0]
    assert row[1]["plain"] == 0
    assert row[1]["joint"][0] == pytest.approx(log(1.0055) - 9 * log(1.0005))
    assert row[1]["joint"][0] > 0 > row[1]["box"][0]


def test_only_newly_confirmed_turns_and_never_fill_flat_calls():
    old = {"plain": -1, "box": [-3, -1], "joint": [-2, -1]}
    now = {"plain": 1, "box": [-1, 3], "joint": [1, 2]}
    assert decide([old, now], -1, 1001) == "PCD"
    assert decide([old, now], -1, 1000) == ""
    assert decide([old, now], 0, 1001) == ""
    assert decide([now, old], 1, 999) == "PCD"
    assert decide([old, dict(now, box=[1, 3])], -1, 1001) == "PBC"


def test_invalid_and_short_windows_are_not_silently_truncated():
    for x in (np.ones((2, 23, 2)), np.full((1, 24, 2), np.nan)):
        with pytest.raises(ValueError, match="invalid index"):
            close(x)
