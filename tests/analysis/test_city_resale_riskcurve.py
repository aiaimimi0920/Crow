import pytest

from scripts.analysis.city_resale_riskcurve import Archive, actions, curve, lookup


def test_ties_combined_before_pooling():
    rows = [(0.1, 0, 1, [1]), (0.1, 1, 2, [0]), (0.2, 2, 1, [0]), (0.2, 3, 1, [1])]
    models = curve(rows, 0)
    assert models[0] == [0.1, 0.2]
    assert lookup(models, 0.15) == (1 / 3, False, 2)
    assert lookup(models, 0.8) == (0.5, False, 2)


def test_one_month_cannot_approve_action():
    rows = [(0.1, 0, 3, [1]), (0.2, 1, 1, [0])]
    assert lookup(curve(rows, 0), 0) == (0.75, False, 2)
    rows = [(0.1, 0, 1, [1]), (0.1, 1, 1, [1])]
    assert lookup(curve(rows, 0), 0.1) == (1, True, 2)


def test_guard_changes_the_action_not_the_score():
    curve1 = ([0], [(0.8, False, 1)])
    curve2 = ([0], [(0.9, True, 2)])
    flags, detail = actions(0.6, [0.2, 0.3, 0.4, 0.6], (curve1, curve2, 0.45))
    assert flags == {"B": False, "A": True, "Y": True, "P": True, "R": True, "H": False}
    assert detail == (0.6, 0.8, 0.9, 1, 2)


def test_warmup_and_equal_month_mass():
    a = Archive()
    for i in range(24):
        if i == 23:
            assert a.calibrate() is None
        a.accept([([1] + [0] * 14, [i % 2] * 6, 0.4)] * (4 if i % 2 else 8))
    both, actual, rate = a.calibrate()
    assert lookup(both, 0.4) == (0.5, False, 24)
    assert rate == pytest.approx(0.5) and actual == both
