from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_path_match import CITIES, Walk, decide, match, paths, pick
from src.analysis.six_month.contracts import add_months


def calendar(n=32, cities=CITIES):
    cal = {}
    for i in range(n):
        month = add_months(date(2013, 1, 1), i)
        day = add_months(month, 1).replace(day=16)
        cal[month] = day, {k: 100 + (i - 6) / 10 for k in cities}
    return cal


def test_exact_means_and_as_of():
    cal = calendar()
    x = paths(cal, date(2013, 12, 1), date(2014, 1, 16), CITIES)
    assert x.shape == (16, 4)
    assert x[0].tolist() == [480, 336, 96, -336]
    with pytest.raises(ValueError, match="unavailable"):
        paths(cal, date(2013, 12, 1), date(2014, 1, 15), CITIES)


def test_ties_and_exclusion_in_both_directions():
    a = np.ones(43, dtype=int)
    a[7] = 0
    assert pick(a) == [7, 0, 13, 19, 25, 31]
    assert pick(a, 1) == [7, 0, 1, 2, 3, 4]
    assert pick(a[:13]) == [7, 0]


def test_best_city_per_month_and_market_only_ties():
    costs = np.zeros((32, 16), dtype=int)
    costs[:, 0] = 1
    market = np.ones(32, dtype=int)
    market[31] = 0
    archive = [
        {"origin": i, "labels": {**dict.fromkeys(CITIES, 1), "market": 0}}
        for i in range(32)
    ]
    sel = match(costs, market, archive)
    assert [r["origin"] for r in sel["T"]] == [0, 6, 12, 18, 24, 30]
    assert [r["origin"] for r in sel["B"]] == [31, 0, 6, 12, 18, 24]
    assert all(r["city"] == min(CITIES[1:]) for r in sel["B"])
    assert all(r["side"] == 0 for r in sel["S"])
    assert [r["origin"] for r in sel["M"]] == [31, 0, 1, 2, 3, 4]


@pytest.mark.parametrize(
    ("votes", "b", "n"),
    [
        ([-1] * 5, 2, 2),
        ([-1] * 4 + [0, 1], 2, -1),
        ([-1] * 5 + [0], -1, -1),
        ([1] * 6, 2, 2),
    ],
)
def test_no_short_vote_or_flat_override(votes, b, n):
    selected = {"B": [{"side": v} for v in votes]}
    pct = decide(dict.fromkeys("UFAQ", 2), selected)["forecast_pct"]
    assert pct["B"] == b and pct["N"] == n and pct["T"] == 2
    assert not any(decide(dict.fromkeys("UFAQ", 0), selected)["forecast_sign"].values())


@pytest.mark.parametrize(("stage", "gap"), [("initial", 2), ("revision", 1)])
def test_latest_month_cannot_be_a_donor_target(stage, gap):
    ref = calendar()
    walk = Walk(calendar(cities=("武汉",)), ref, stage)
    m = add_months(date(2013, 12, 1), gap + 6)
    at = add_months(m, gap).replace(day=12 if gap == 2 else 16)
    walk.advance(m, at)
    assert not walk.archive
    walk.advance(add_months(m, 1), add_months(at, 1))
    assert len(walk.archive) == 1
    assert walk.archive[0]["target_month"] == str(m)[:7]
    assert walk.archive[0]["labels"]["market"] == 1


def test_reject_overlap_and_future_release():
    ref = calendar()
    with pytest.raises(ValueError, match="overlapping"):
        Walk(ref, ref, "initial")
    walk = Walk(calendar(cities=("武汉",)), ref, "initial")
    ref[date(2014, 8, 1)] = date(2015, 1, 1), dict.fromkeys(CITIES, 100.0)
    with pytest.raises(ValueError, match="unreleased"):
        walk.advance(date(2014, 9, 1), date(2014, 11, 12))
