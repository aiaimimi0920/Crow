from fractions import Fraction as Q

import pytest

from scripts.analysis.city_resale_ordinalinversion import (
    cell,
    curve,
    durable,
    frontier,
    missed,
)


def sample(j, r=True):
    return {
        "forecast_pct": dict.fromkeys("NLJ", j),
        "rank": {"P": 1, "B": 2} if r else None,
        "observed_pct": -j,
        "observed_sign": -j,
    }


high = {"P": 2, "B": 1}
low = {"P": 0, "B": 4}


@pytest.mark.parametrize(
    "j,tick,peers,tag",
    [(1, 999, [high, high, low], "B"), (-1, 1001, [low, low, high], "C")],
)
def test_direction_and_last_month_use_different_rank(j, tick, peers, tag):
    v = cell(sample(j), peers, tick)
    f = v["forecast_sign"]
    assert f["P"] == f["A"] == f[tag] == -j and f["D"] == j
    u = cell(sample(j), peers, 1000)["forecast_sign"]
    assert u["P"] == j and u["A"] == -j


def test_touching_or_missing_peer_is_not_inverted():
    assert cell(sample(1), [high, {"P": 1, "B": 0}], 999)["forecast_sign"]["A"] == 1
    rows = [
        cell(sample(1), [], 999),
        cell(sample(-1), [], 1001),
        cell(sample(-1, False), [None], 1001),
    ]
    assert missed([{"cities": dict(enumerate(rows))}]) == {
        "no_peer": 2,
        "missed_rise": 1,
        "missed_fall": 1,
        "unranked": 1,
    }


def test_threshold_drops_whole_tie_block_including_one():
    rows = [
        (0, "2018", "a", 1, Q(1, 3), 1, -1, True),
        (1, "2018", "b", 1, Q(1, 3), 1, 0, False),
        (1, "2018", "c", 1, Q(1), -1, 2, True),
    ]
    assert curve(rows, 1, [Q(0), Q(1, 3), Q(1)]).tolist() == [
        [1, 0, 1, 1],
        [-1, -1, 2, 2],
        [0, 0, 0, 0],
    ]


def test_spacing_uses_both_sides_and_best_two_years():
    rows = [
        (i, str(2018 + i // 12), "a", 1 if i % 2 else -1, Q(1), 1, 0, True)
        for i in [0, 1, 12, 24]
    ]
    assert durable(rows, 0, 0)
    assert not durable(rows[:-1], 0, 0)
    assert not durable(rows, 0, 1)


def test_joint_threshold_counts_and_unreachable_local_rule():
    rows = [
        {"origin": str(y) + "-01-12", "cities": {"a": cell(sample(1), [high], 1000)}}
        for y in range(2018, 2021)
    ]
    g = {"windows": rows, "groups": {"primary": ["a"]}}
    z = frontier({"initial": g, "revision": g}, ["primary"], False)
    assert z["pairs"] == 4 and z["robust"] == 2
    assert frontier({"initial": g}, ["primary"], True)["positive"] == 0
