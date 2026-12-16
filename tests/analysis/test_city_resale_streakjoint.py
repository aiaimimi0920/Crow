import pytest

from scripts.analysis.city_resale_streakjoint import align, hold, paired


def test_hold_requires_real_opposition_and_initial_support():
    assert hold(1, -2, 3) == (1, 2)
    assert hold(1, -2, -1) == (-2, -2)
    assert hold(0, -2, 1) == (-2, -2)
    assert hold(-2, 0, -1) == (0, 0)
    initial = [("t", "12", {"x": {"R": 1}})]
    with pytest.raises(ValueError, match="unavailable"):
        align(initial, initial)
    assert align(initial, [("t", "16", {"x": {"R": -2, "J": 3}})]) == [
        ["t", "x", 1, -2, 3]
    ]
    assert initial == [("t", "12", {"x": {"R": 1}})]


def test_joint_draws_reuse_months_for_both_editions():
    a = [(i, -i) for i in range(1, 18)]
    b = [(-x, -y) for x, y in a]
    q = paired([a, b], 6, 48)
    assert q["joint"] == 0 and q["bands"][-1] == [[0, 0], [0, 0]]
    assert paired([a, a], 6, 48)["joint"] == 4000
    with pytest.raises(ValueError, match="misaligned"):
        paired([a, b[1:]], 6, 48)


def test_zero_hit_gain_cannot_be_a_fractional_win():
    rows = [(v, 0) for v in (1, 1, 1, -3)]
    q = paired([rows], 1, 48)
    from random import Random

    rng = Random(20261216)
    assert q["joint"] == sum(
        all_draw.count(3) == 0
        for all_draw in ([rng.randrange(4) for _ in range(4)] for _ in range(4000))
    )
