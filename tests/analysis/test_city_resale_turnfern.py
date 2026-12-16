from datetime import date

import pytest

from scripts.analysis.city_resale_turnfern import Learner, features, leaves, update


def test_leaf_smoothing_and_month_mass():
    m = Learner()
    a = [True] * 9
    b = [False] * 9
    assert len(leaves(a, True)) == 27 and len(leaves(a, False)) == 9
    for i in range(11):
        m.observe(f"2020-{i + 1:02d}", [(a, 1, 0)] * 10)
    assert m.predict(a) is None
    m.observe("2020-12", [(b, 0, 1)])
    p = m.predict(b)
    assert p[0] == pytest.approx([11 / 12, 11 / 18, 11 / 18])
    assert p[1] == pytest.approx([1 / 12, 7 / 18, 7 / 18])


def test_same_day_and_latest_price_are_not_training_targets():
    m = Learner()
    pending = {"2020-01-12": {"x": ([True] * 9, 1)}}
    update(m, pending, {}, "2020-07", "2020-09-12")
    assert pending and not m.months
    cal = {date(2020, i, 1): (date(2020, i + 1, 18), {"x": 1001}) for i in range(2, 8)}
    with pytest.raises(ValueError, match="future training"):
        update(m, pending, cal, "2020-08", "2020-08-18")
    update(m, pending, cal, "2020-08", "2020-09-12")
    assert not pending and m.months == 1


def test_market_excludes_self_and_ties_are_not_opposition():
    old = {k: {"R": x} for k, x in zip("abc", [-2, 1, -1], strict=True)}
    now = {k: {"R": x, "J": -1} for k, x in zip("abc", [1, -1, 1], strict=True)}
    prices = {k: [1000, 1000, x] for k, x in zip("abc", [999, 999, 1000], strict=True)}
    assert features(old, now, {"a": 3}, prices, "abc", "a") == [True] * 6 + [False] * 3
