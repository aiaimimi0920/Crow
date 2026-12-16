import pytest

from scripts.analysis.city_resale_aftershock import action
from scripts.analysis.city_resale_demand import FIELDS, confirm


@pytest.mark.parametrize("s", [-1, 1])
def test_preceding_big_move(s):
    v = dict.fromkeys("BLFC", s)
    p = action(-s, -s, [1000 + 10 * s, 1000, 1000 - s], v, False)
    assert p["B"] == p["V"] == p["P"] == s / 2
    assert p["H"] == -s
    assert action(-s, -s, [1000 + 9 * s, 1000, 1000], v, True)["B"] == -s


def test_last_not_first():
    v = dict.fromkeys("BLFC", 1)
    p = action(-1, -1, [1020, 1000, 990], v, True)
    assert p["B"] == p["P"] == -1
    assert p["Q"] == 0.5


def test_missing_or_rounded_confirmation():
    p = action(-1, 0.5, [1010, 1000, 1000], confirm(None), True)
    assert p["P"] == p["D"] == 0.5 and p["B"] == -1
    v = confirm(dict(zip(FIELDS, [3, 1, 3, 0], strict=True)))
    assert action(-1, -1, [1010, 1000, 1000], v, True)["B"] == -1


def test_zero_untouched():
    assert set(action(0, 0, [1020] * 3, dict.fromkeys("BLFC", 1), True).values()) == {0}
