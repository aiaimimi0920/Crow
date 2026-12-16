"""Verify fixed margins by assigning months to cities, not cities to months."""

from collections import Counter
from itertools import combinations
from math import prod

import numpy as np
import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, tables
from tests.analysis.test_city_resale_pathdip_replay import LAST as DIP
from tests.analysis.test_city_resale_pathdip_replay import SHA as DIP_SHA
from tests.analysis.test_city_resale_pathvolume_replay import LAST as VOLUME

LAST = "city-resale-pathmargin-20261216-v1.json"
SHA = "465c7e004d0d0308f2e419956160f0b01066fb2952f605e1e5a1a75026e04cda"


def verify(ref, observed, hist):
    n = sum(hist.values())
    assert ref["hist"] == {str(k): v for k, v in hist.items() if v}
    assert ref["actual"] == observed and hist[observed] > 0
    assert ref["expected"] == sum(x * v for x, v in hist.items()) / n
    assert ref["tail"] == sum(v for x, v in hist.items() if x >= observed) / n


def verify_both(ref, cells, rises):
    if not cells:
        assert ref is None
        return
    need = Counter(t for t, _ in rises)
    cities = Counter(k for _, k in rises)
    paths = [(need, set())]
    for k, n in cities.most_common():
        new = []
        for remaining, selected in paths:
            eligible = [t for t in remaining if (t, k) in cells]
            for times in combinations(eligible, n):
                new.append(
                    (remaining - Counter(times), selected | {(t, k) for t in times})
                )
        paths = new
    assert len(paths) == ref["tables"] and all(not left for left, _ in paths)
    for a in "PBCD":
        chosen = {v for v, s in cells.items() if a in s}
        hist = Counter(len(chosen & selected) for _, selected in paths)
        verify(ref["arms"][a], len(chosen & rises), hist)


def verify_month(ref, cells, rises):
    for a in "PBCD":
        chosen = {p for p, v in cells.items() if a in v}
        hist = np.array([1], dtype=np.int64)
        for t in {i for i, _ in rises}:
            row = {p for p in cells if p[0] == t}
            counts = [len(set(v) & chosen) for v in combinations(row, len(row & rises))]
            hist = np.convolve(hist, np.bincount(counts))
        assert sum(hist) == ref["tables"]
        verify(ref["arms"][a], len(chosen & rises), dict(enumerate(hist.tolist())))


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_margin_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][DIP] == DIP_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    _, prices = tables(read)
    prior = read(DIP)["publication_proxy"]
    volume = read(VOLUME)["publication_proxy"]
    for stage, z in doc["publication_proxy"].items():
        g = prior[stage]
        kinds = {q["origin"]: q["kind"] for q in volume[stage]["tables"]}
        groups = g["groups"]
        for group in ("primary", "joint", "market16", "combined"):
            ids = (
                groups[group]
                if group != "combined"
                else groups["joint"] + groups["market16"]
            )
            for kind in ("weekly", "monthly"):
                ref = z["margin"][group][kind]
                cells = {
                    (ix(t), k): r[2]
                    for t, rows in g["dips"].items()
                    if kinds[t] == kind
                    for k, r in rows.items()
                    if k in ids
                }
                if not cells:
                    assert ref is None
                    continue
                rises = {
                    (t, k)
                    for t, k in cells
                    if (prod(prices[t + h][k] for h in range(1, 7)) - 10**18) > 10**6
                }
                verify_month(ref["month"], cells, rises)
                verify_both(ref["both"], cells, rises)
                assert len(ref["spaced"]) == 6
                for j, q in enumerate(ref["spaced"]):
                    sub = {p: v for p, v in cells.items() if p[0] % 6 == j}
                    verify_both(q, sub, rises.intersection(sub))
    assert doc["diagnostic_only"] and not doc["passed"]
    assert doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
