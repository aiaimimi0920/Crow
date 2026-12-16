import numpy as np
import pytest

from scripts.analysis.run_city_warning_shuffle import assignments, choice, votes


def test_exact_half_does_not_count_or_include_original() -> None:
    alert = {"ticks": [1000, 1000, 990], "side": 1, "parent": True, "two": True}
    assert not choice(alert, np.array([True, False, True]))["both"]
    assert choice(alert, np.array([True, True, True]))["both"]
    with pytest.raises(ValueError, match="original"):
        choice(alert, np.array([False, True, True]))


def test_same_panel_never_votes_for_its_own_warning() -> None:
    order = assignments(8)
    assert np.array_equal(order, assignments(8))
    assert np.all(np.sort(order, axis=1) == np.arange(52))
    w = np.zeros(52, dtype=int)
    w[[0, 1, 4, 5]] = 1
    n = -w
    ok = votes(order, w, n, 1)
    assert ok[0, 0] and ok[0, 4] and not ok[0, 16]
    n[16:21] = -1
    n[24:28] = -1
    assert votes(order, w, n, 1)[0, 0]
    n[28] = -1
    assert not votes(order, w, n, 1)[0, 0]
