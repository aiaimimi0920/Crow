"""A three-month-old sign is not a settled label."""

import pytest

from scripts.analysis.city_resale_pacefade import proposal, slower


@pytest.mark.parametrize("h", [-1, 1])
def test_gap_and_strict_thresholds(h):
    x = [h * j for j in (6, 6, 6, 3, 3, 3)]
    y = {"P": 1.5 * h, "B": h, "C": 1.5 * h}
    assert slower(x, h)
    assert not slower([h * j for j in (4, 4, 4, 3, 3, 3)], h)
    assert proposal(h, None, x, y)["P"] == h
    assert proposal(h, -3 * h, x, y)["P"] == h
    assert proposal(h, 2 * h, x, y)["D"] == h / 2
    assert proposal(h, 3 * h, x, y)["D"] == -h / 2
    assert proposal(h, 3 * h, x, y)["C"] == h


def test_reverse_size():
    ref = {"P": 0.5, "B": 0.5, "C": 1}
    assert proposal(1, 3, [-5] * 6, ref) == {"P": 1, "B": 1, "C": 1.5, "D": 1}
