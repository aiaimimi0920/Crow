from fractions import Fraction as Q
from itertools import product

import pytest

from scripts.analysis.city_resale_weekpair import (
    bounds,
    compare,
    decide,
    evidence,
    relative,
    side,
)


@pytest.mark.parametrize("scale,r", [(1000, -123), (100, 35)])
def test_extremes_match_shared_area(scale, r):
    result = bounds([200, r], scale)
    totals = [
        Q(400 + i, 2) * (1 + Q(2 * scale, 2 * (scale + r) + j))
        for i, j in product((-1, 1), repeat=2)
    ]
    assert result["both"] == (min(totals), max(totals))
    assert bounds([0, r], scale) == {}
    assert bounds([200, -scale], scale).keys() == {"now"}
    assert bounds([200, None], scale).keys() == {"now"}


def test_peers_exclude_self_and_must_separate():
    rows = {k: {"both": (x, x)} for k, x in enumerate([2, 1, 1, 3, 3])}
    assert relative(rows, 0, "both") == 0
    assert relative(rows, 1, "both") == -1
    assert relative(dict(list(rows.items())[:4]), 0, "both") is None
    assert side(1, 2, (2, 3)) == 0


@pytest.mark.parametrize("h", [-1, 1])
def test_joint_filter_does_not_impute_prior(h):
    old: dict = {k: [100, 0] for k in "abcde"}
    new = {**old, "a": [100 - 20 * h, 0]}
    e = evidence(compare(old, new, "GJ"), "a")
    assert decide(e, h) == "PABCD"
    assert decide(e, 0) == ""
    assert decide({**e, "prior": 0}, h) == "BCD"
    assert decide({**e, "rel_both": None}, h) == "AD"
    old["a"] = [100, None]
    assert decide(evidence(compare(old, new, "GJ"), "a"), h) == "D"
