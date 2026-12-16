from collections import Counter
from datetime import date
from itertools import product

import pytest

from scripts.analysis.city_resale_regimefront import (
    boundary,
    flags,
    learn,
    point,
    shares,
    take,
)
from src.analysis.six_month.contracts import add_months


def test_matching_excludes_target_and_not_flat_peers():
    groups = {"joint": list("abcd"), "market16": list("efg")}
    cs = {
        k: {"regime": [0.8], "forecast_sign": {"J": j}}
        for k, j in zip("abcdefg", [1, 0, -1, -1, -1, 0, 1], strict=True)
    }
    assert shares(cs, groups) == {"a": [2, 3, 1, 3]}
    cs["e"]["regime"] = [2 / 3]
    assert not shares(cs, groups)


def test_ratio_ties_and_cross_pool_coordinates():
    row = [1, 2, 2, 3]
    f = [point(row)]
    assert flags(row, f, []) == "PB"
    assert flags([2, 3, 1, 2], f, []) == "C"
    assert flags([3, 4, 3, 4], f, f) == "PABCD"
    assert flags(None, f, f) == ""


def test_boundary_matches_all_upward_closed_sets():
    points = [point([x, 3, y, 3]) for x, y in product([1, 2], repeat=2)]
    sets = []
    for mask in product([0, 1], repeat=4):
        chosen = {q for q, flag in zip(points, mask, strict=True) if flag}
        if all(take(list(chosen), q) == (q in chosen) for q in points):
            sets.append(chosen)
    for vals in product([-1, 0, 1], repeat=4):
        counts = dict(zip(points, vals, strict=True))
        scores = [sum(counts[q] for q in chosen) for chosen in sets]
        best = set.intersection(
            *(v for v, s in zip(sets, scores, strict=True) if s == max(scores))
        )
        result = boundary(counts)
        assert {q for q in points if take(result, q)} == best


def test_only_strictly_mature_labels_used():
    c = {"votes": [1, 3, 2, 3], "observed_sign": -1, "forecast_sign": {"J": 1}}
    w = {"origin": "2021-01-12", "cities": {"k": c}}
    groups = {"joint": ["k"], "market16": []}
    seen: dict = {("joint", s): Counter() for s in (0, 1)}
    july = date(2021, 7, 1)
    assert not learn(w, seen, groups, {}, july, "2021-08-16")
    cal = {add_months(july, -j): (date(2021, 8, 16), {"k": 999}) for j in range(6)}
    aug = date(2021, 8, 1)
    with pytest.raises(ValueError, match="unreleased"):
        learn(w, seen, groups, cal, aug, "2021-08-16")
    assert learn(w, seen, groups, cal, aug, "2021-09-16")
    assert all(v == {point(c["votes"]): 1} for v in seen.values())
