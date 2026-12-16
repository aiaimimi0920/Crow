import pytest

from scripts.analysis.city_resale_jointbound import components, feasible, options


def row(i, ticks, s):
    return {"city": "a", "i": i, "ticks": ticks, "s": s, "options": options(ticks)}


def test_shared_months_can_make_the_rowwise_bound_unattainable():
    # The second six-month return must exceed the first at every point.
    a = [999] + [1000] * 5
    b = [1000] * 5 + [1001]
    assert not feasible(a + [1001], [(0, 1), (1, -1)])
    assert feasible(a + [1001], [(0, -1), (1, 1)])
    q = components([row(0, a, 1), row(1, b, -1)])[0]
    assert q["outer"] == [-2, 2] and q["bound"] == [-2, 0]


def test_equal_level_has_a_distinct_non_strict_constraint():
    assert feasible([1000] * 6, [(0, 0)])
    assert not feasible([1000] * 6, [(0, 0), (0, 1)])
    assert options([1001] * 6) == [1] and options([999] * 6) == [-1]


def test_same_month_must_have_one_value_and_disjoint_targets_split():
    a = row(0, [1000] * 6, 1)
    with pytest.raises(ValueError, match="conflicting"):
        components([a, row(5, [999] + [1000] * 5, -1)])
    assert len(components([a, row(6, [1000] * 6, -1)])) == 2
