from datetime import date

import pytest

from scripts.analysis.city_resale_switchpool import Pool, decide, mix
from src.analysis.six_month.contracts import add_months

X = (1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0)
UP = (X, (1, 1))
DOWN = (X, (-1, -1))
F = {"H": 1, "A": 1, "B": 1, "R": 1}


def test_shared_city_gets_one_vote_even_if_actions_disagree():
    a = {"a": UP, "b": UP}
    b = {"b": DOWN, "c": DOWN}
    rows, n = mix(a, b)
    assert n == 1 and rows.count(UP) == rows.count(DOWN) == 3
    assert mix({"x": UP}, {}) == ([UP, UP], 0)


def test_fill_uses_own_month_where_present_and_preserves_cutoff():
    fit = Pool()
    for i in range(48):
        start = str(add_months(date(2013, 5, 12), i))
        fit.add(start, {"a": DOWN} if i % 2 else {}, {"a": UP})
    (n, left, full, floor), detail = fit.estimate(X, [24, 18, None, {}])
    assert (n, left) == (48, 36)
    assert detail == [24, 24, False, [0, 0]]
    assert full["B"] == [0.5, 0.5] and floor["avg"] == [0.5, 0.5]
    with pytest.raises(ValueError, match="inconsistent"):
        fit.estimate(X, [23, 18, None, {}])


def test_existing_and_added_switches_are_exclusive():
    full = {"B": [1, -0.5], "L": [-0.5, 1]}
    for old in (True, False):
        record = ([50, 39, full, {"avg": [0.2, 0]}], [5, 4, old, [-1, 1]])
        f, tag = decide(F, record)
        assert f["B"] == -0.5 and tag == "kept"
        assert (f["P"] == -0.5) == old and (f["T"] == -0.5) != old
        assert f["L"] == f["R"] == 1


def test_unqualified_month_does_not_inherit_single_model_action():
    f, tag = decide(
        dict(F, B=-0.5, R=-0.5),
        ([40, 32, {"B": [1, 1], "L": [1, 1]}, {}], [0, 0, False, [1, 1]]),
    )
    assert tag == "short" and f["B"] == f["R"] == 1
    assert f["C"] == f["Y"] == -0.5
