from fractions import Fraction as Q

import pytest

from scripts.analysis.city_resale_breadthquota import (
    blocks,
    convert,
    flows,
    hindsight,
    plan,
    quota,
    take,
)


def sample(j, r, y):
    return {
        "forecast_pct": dict.fromkeys("NLJ", j),
        "forecast_sign": {"J": j},
        "rank": {"J": j, "P": r},
        "observed_sign": y,
        "observed_pct": y,
    }


def test_rate_and_symmetric_truncation():
    cells = {"a": sample(1, 0, 1), "b": sample(-1, 1, -1)}
    old = {"a": sample(-1, 0, 1), "b": sample(-1, 1, -1)}
    assert flows(cells, old, {"a": 1000, "b": 1000}, {"a": 1001, "b": 1000}, "ab") == (
        -Q(1, 4),
        Q(1, 2),
    )
    assert quota(52, -Q(1, 8), -Q(1, 2)) == -6
    assert quota(16, Q(1, 52), Q(1, 3)) == 0
    assert quota(16, Q(1, 2), -Q(1, 2)) == 0


def test_block_never_skips_ties_or_splits_them():
    assert take([["a"], ["b", "c"], ["d"]], 2) == ["a"]
    assert take([["a"], ["b", "c"], ["d"]], 3) == ["a", "b", "c"]


@pytest.mark.parametrize("s", [-1, 1])
def test_unanimous_calls_can_also_change(s):
    cells = {"a": sample(s, s, -s), "b": sample(s, -s, s), "c": sample(s, 0, s)}
    p = plan(cells, "abc", *[-s * Q(1, 2)] * 3)
    assert p["chosen"]["P"] == [] and p["chosen"]["D"] == ["b"]
    assert convert(cells["b"], "b", p)["forecast_sign"]["D"] == -s
    assert blocks(cells, "abc", -s, True) == [["b"], ["c"], ["a"]]


def test_correct_count_may_score_worse_than_no_action():
    cells = {
        "a": sample(-1, 5, -1),
        "b": sample(-1, 4, 1),
        "c": sample(-1, 3, -1),
        "d": sample(0, 0, 1),
    }
    w = {"cities": cells, "plans": {"joint": {}}}
    assert hindsight(w, "abcd", "joint", True) == {
        "need": 1,
        "selected": ["a"],
        "net": -1,
        "remaining": 0,
        "best": 0,
    }
    assert hindsight(w, "abcd", "joint", False)["remaining"] == 1
    w["plans"] = {}
    assert not hindsight(w, "abcd", "joint", True)["selected"]


def test_no_outcome_dependency_in_allocation():
    x = {"a": sample(-1, 2, -1), "b": sample(-1, 0, 1)}
    y = {k: {**v, "observed_sign": -v["observed_sign"]} for k, v in x.items()}
    assert plan(x, "ab", *[Q(1, 2)] * 3) == plan(y, "ab", *[Q(1, 2)] * 3)
