"""Independent decision reconstruction and staircase optimizer (not matching)."""

from collections import Counter
from itertools import accumulate

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_pacefade_replay import paths
from tests.analysis.test_city_resale_shibeta_replay import LAST as PARENT
from tests.analysis.test_city_resale_shibeta_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_shibor_replay import calc, daily

LAST = "city-resale-shifront-20261216-v1.json"
SHA = "a650656b5fda4437c579631a3a74bb1368fcc8400f6e42dd9aaf0b26d7dc833a"


def stairs(points):
    # For increasing x take a nondecreasing prefix of the descending y list.
    levels = sorted({y for x, y, v in points}, reverse=True)
    scores = [0] * (len(levels) + 1)
    for col in sorted({x for x, y, v in points}):
        bucket = Counter()
        for x, y, v in points:
            if x == col:
                bucket[y] += v
        gains = accumulate((bucket[k] for k in levels), initial=0)
        scores = [a + b for a, b in zip(accumulate(scores, max), gains, strict=True)]
    return max(scores)


def upper(events):
    by_month = Counter()
    cells = {-1: [], 1: []}
    for t, h, x, y, v in events:
        by_month[t, h] += v
        cells[h].append((x, y, v))
    return {
        "n": len(events),
        "rescues": sum(v > 0 for *_, v in events),
        "monotone": stairs(cells[-1] + cells[1]),
        "split": sum(stairs(seq) for seq in cells.values()),
        "month_sign": sum((+by_month).values()),
    }


def rebuild(g, old, rates, lag):
    moves = {}
    hist = []
    for w in g["windows"]:
        t = w["origin"]
        values = calc(rates, w["issued_on"], lag)["twice"][1:]
        for k, r in old.get(t, {}).items():
            f = w["cities"][k]["forecast_pct"]["A"]
            if r["D"] * f >= 0:
                continue
            h = 1 if f > 0 else -1
            q = [x * h for x in values]
            if min(q) <= 2:
                continue
            peak = None
            flags = ""
            if len(hist) >= 12:
                peak = [
                    (max if h == 1 else min)(v[i] for v in hist[-12:]) * h
                    for i in (0, 1)
                ]
                flags = {
                    (True, True): "PBCD",
                    (True, False): "BD",
                    (False, True): "CD",
                    (False, False): "",
                }[q[0] > peak[0], q[1] > peak[1]]
            moves.setdefault(t, {})[k] = {"peak": peak, "strength": q, "actions": flags}
        hist.append(values)
    return moves


def verify_caps(z, g, moves, labels):
    for tag, s in z["signal"].items():
        points = []
        rest = []
        for w in g["windows"][0 if tag == "primary" else 19 :]:
            t = w["origin"]
            for k, m in moves.get(t, {}).items():
                if k not in g["groups"][tag]:
                    continue
                f = w["cities"][k]["forecast_pct"]["A"]
                y = labels[t, k]
                v = int(y * f < 0) - int(y * f > 0)
                points.append((t, 1 if f > 0 else -1, *m["strength"], v))
                if not (
                    "2014-07" <= t[:7] < "2015-11" or "2016-09" <= t[:7] < "2017-09"
                ):
                    rest.append(points[-1])
        assert s["hindsight_only"] == {"all": upper(points), "outside": upper(rest)}


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_extremes_and_stairs():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    rates = daily(doc)
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        old = paths(stage, g, dates, prices)
        z = doc["publication_proxy"][stage]
        for lag, reported in [(0, z), (5, z["delayed"])]:
            moves = rebuild(g, old, rates, lag)
            assert moves == reported["rows"]
            verify_stats(reported, g, labels, moves)
            verify_caps(reported, g, moves, labels)
            if not lag:
                verify_loss(z, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
