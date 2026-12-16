from datetime import date

import pytest

from scripts.analysis.city_resale_switchblocks import Blocks, decide
from src.analysis.six_month.contracts import add_months

X = (1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0)
F = {"H": 1, "A": 1, "N": 1, "D": 1}


def build(n, skip=()):
    fit = Blocks()
    start = date(2013, 5, 12)
    for i in range(n):
        payoff = 1 if 17 <= i < 29 else -1
        fit.add(
            str(add_months(start, i)),
            [] if i in skip else [(X, (payoff, 1))] * (i % 3 + 1),
        )
    return fit


def score(fit):
    return fit.evaluate(X, (len(fit.months), fit.months[-1], fit.estimate(X)))


def test_overlapping_deletions_reach_the_middle_across_years():
    n, left, full, worst = score(build(48))
    assert n == 48 and left == 36
    assert full["B"] == [-0.5, 1]
    assert worst["avg"] == worst["L"] == worst["B"] == [-1, 1]


def test_empty_calendar_month_counts_in_deletion_but_not_minimum_history():
    assert score(build(48, [23]))[1] == 35
    assert not score(build(48, [23]))[3]
    assert score(build(50, [11, 23, 35, 47]))[1] == 35
    assert score(build(51, [11, 23, 35, 47]))[1] == 36


def test_separate_delayed_start_from_failed_direction_or_mae():
    full = {"B": [1, -0.5], "L": [-0.5, 1]}
    f, tag = decide(F, [40, 32, full, {}])
    assert tag == "short" and f["R"] == f["B"] == 1 and f["T"] == -0.5
    worst = {**full, "avg": [0.1, 0]}
    f, tag = decide(F, [50, 38, full, worst])
    assert tag == "unstable" and f["R"] == -0.5 and f["B"] == 1
    f, tag = decide(F, [50, 38, full, dict(worst, avg=[0.1, 0.2])])
    assert tag == "kept" and f["B"] == -0.5 and f["P"] == f["L"] == 1


def test_missing_month_and_wrong_full_model_rejected():
    fit = build(36)
    with pytest.raises(ValueError, match="nonconsecutive"):
        fit.add("2016-06-12", [])
    with pytest.raises(ValueError, match="full-history"):
        fit.evaluate(X, (36, fit.months[-1], None))
