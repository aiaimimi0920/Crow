from itertools import combinations

import pytest

from scripts.analysis.city_resale_provincesync import (
    audit,
    chance,
    comparisons,
    flags,
    turn,
)


@pytest.mark.parametrize("h", [-1, 1])
def test_relative_cross_requires_nonoverlap_and_enough_peers(h):
    def price(x):
        return (x - 1, x, x + 1)

    peers = [(price(0), price(0))] * 8
    good = (price(3 * h), price(-3 * h))
    touching = (price(2 * h), price(-2 * h))
    assert turn(good, peers, h, True) == (True, True)
    assert turn(good, peers[:-1], h, True) == (True, False)
    assert turn(touching, peers, h, True) == (True, False)
    assert turn(touching, peers, h, False) == (True, True)
    assert turn(good, peers, -h, True) == (False, False)


def test_same_province_not_self():
    yes = (True, True, True)
    no = (True, False, False)
    assert flags(yes, []) == "A"
    assert flags(yes, [no]) == "AC"
    assert flags(yes, [yes]) == "PABCD"
    assert flags(yes, [yes, no]) == "PACD"
    assert not flags(no, [yes])


def test_without_replacement():
    for draws in range(6):
        groups = list(combinations(range(5), draws))
        assert chance(5, 2, draws) == pytest.approx(
            sum(bool({1, 2}.intersection(g)) for g in groups) / len(groups)
        )
    with pytest.raises(ValueError):
        chance(2, 1, 3)


def test_error_clustering_separate_from_live_alerts():
    def cell(h, actual, f):
        return {"forecast_sign": {"J": h}, "observed_sign": actual, "flags": f}

    w = {
        "origin": "2020-01-12",
        "complete": True,
        "cities": {
            "a": cell(1, -1, "PA"),
            "b": cell(1, -1, "PA"),
            "c": cell(1, 1, ""),
            "d": cell(-1, 1, "A"),
        },
    }
    rows = list(comparisons([w], {"a": "湖北", "b": "湖北", "c": "湖南", "d": "湖南"}))
    a = audit(rows, ["a", "b", "c", "d"])
    assert a["net"] == a["synchronous_errors"] == 2
    assert a["expected_sync"] == a["random_net"] == 1
    assert a["drop_province"] == a["no_hubei"] == 0
