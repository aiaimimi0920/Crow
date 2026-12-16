from collections import Counter
from itertools import combinations

import pytest

from scripts.analysis.city_resale_volstrata import histogram, reassign, route


def test_all_draw_sizes_and_ties():
    v = [-1, 0, 1, 1, -1, 0, -1]
    for n in range(len(v) + 1):
        assert histogram([{"net": x} for x in v], n) == Counter(
            map(sum, combinations(v, n))
        )
    with pytest.raises(ValueError):
        histogram([{"net": 2}], 1)


def test_prior_only_and_never_seen_center():
    r = {"city": "天津", "origin": "2018-03-12", "actions": "C", "last": None}
    assert route(r, "k")["actions"] == "BC"
    assert route(dict(r, last="2016-01-12"), "k")["actions"] == "B"
    assert (
        route(dict(r, city="温州", actions="PB", last="2017-12-12"), "k")["actions"]
        == "PD"
    )


def test_reassign_never_crosses_groups():
    rows = [
        {"group": g, "net": n, "actions": a, "year": "2019"}
        for g, n, a in [("A", 1, "P"), ("A", -1, ""), ("B", -1, "P")]
    ]
    d = reassign(rows, ("year",))
    assert d["distribution"] == [[-2, 1], [0, 1]]
    assert d["free_net"] == 1 and d["expected"] == -1
    assert (d["free"], d["movable"], d["n"]) == (1, 1, 2)
    assert reassign([], ("year",))["distribution"] == [[0, 1]]
