"""Independently remove training months and verify every retained risk component."""

from collections import defaultdict
from fractions import Fraction
from math import exp, prod

import numpy as np
import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, tables
from tests.analysis.test_city_resale_pathfield_replay import LAST as PARENT
from tests.analysis.test_city_resale_pathfield_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_pathquota_replay import cohorts
from tests.analysis.test_city_resale_pathsplit_replay import LAST as SPLIT
from tests.analysis.test_city_resale_pathsplit_replay import features, training
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-pathomit-20261216-v1.json"
SHA = "8fc24221c23f5789553a4a441979944346a0f59e65c6556a3a931806d1acff95"


def refit_check(blocks, snapshot, targets, ref, pool):
    enrolled = [b for b in blocks if b]
    assert ref["months"] == len(enrolled)
    if len(enrolled) < 12:
        assert set(ref) == {"months"}
        return
    peers = snapshot[next(iter(targets))][1]
    pressure = Fraction(len(peers), len(pool))
    train = [Fraction(len(b) - 1, len(pool) - 1) for b in enrolled]
    assert ref["state"] == (
        "low" if pressure < min(train) else "high" if pressure > max(train) else "in"
    )
    x, events = zip(*(r for b in enrolled for r in b), strict=True)
    data = np.stack(x)
    for a, (yes, n) in zip("qbc", np.stack(events).transpose(1, 2, 0)[:3], strict=True):
        beta = np.array(ref["beta"][a])
        p = 1 / (1 + np.exp(-data @ beta))
        penalty = beta.copy()
        penalty[0] = 1 / (1 + exp(-beta[0])) - 0.5
        assert np.max(abs((yes - n * p) @ data - penalty)) < 2e-10
    assert ref["risk"].keys() == targets
    for k in targets:
        q, b, c = [
            1 / (1 + exp(-snapshot[k][0] @ np.array(ref["beta"][a]))) for a in "qbc"
        ]
        assert abs(b + q * (c - b) - ref["risk"][k]) < 6e-13


def assess(k, ref, reported):
    robust = {}
    for width, variants in ref.items():
        valid = [v for v in variants if v["months"] >= 12]
        risk = [v["risk"][k] for v in valid]
        confident = [v for v in valid if v["risk"][k] > 0.5]
        count = sum(v["state"] == "in" for v in confident)
        assert reported[width] == {
            "n": len(variants),
            "valid": len(valid),
            "min": min(risk, default=None),
            "max": max(risk, default=None),
            "flip": len(confident),
            "inside": sum(v["state"] == "in" for v in valid),
            "supported": count,
        }
        robust[width] = count == len(variants)
        if width == "6":
            pure = len(confident) == len(variants)
    flags = "".join(
        a
        for a, w in zip("PBC", ["6", "1", "12"], strict=True)
        if robust["0"] and robust[w]
    )
    return flags + ("D" if pure else "")


def verify(stage, g, z, prior, dates, prices):
    seq = g["windows"]
    labels = {
        (w["origin"], k): (
            prod(prices[ix(w["origin"]) + j][k] for j in range(1, 7)) - 10**18
        )
        / 10**16
        for w in seq
        for k in w["cities"]
    }
    ledger = {
        (r["origin"], r["city"]): r
        for group in ("joint", "market16")
        for r in z["audit"][group]["ledger"]
    }
    moves = defaultdict(dict)
    expected = defaultdict(set)
    for name, ids, pool in cohorts(g["groups"]):
        blocks = {}
        for i, w in enumerate(seq):
            r = prior[i]
            targets = {
                k for k in ids if k in r["rows"] and r["rows"][k]["scores"]["P"] > 0.5
            }
            if not targets:
                continue
            t = w["origin"]
            expected[t].add(name)
            m = ix(t) - (2 if stage == "initial" else 1)
            assert ix(w["reference_month"]) == m
            assert w["issued_on"] == (t if stage == "initial" else dates[m])
            ends = [
                j
                for j in range(20, i)
                if ix(seq[j]["origin"]) + 6 < m
                and max(dates[ix(seq[j]["origin"]) + h] for h in range(1, 7))
                < w["issued_on"]
            ][-36:]
            assert len(ends) == 36
            item = z["fits"][t][name]
            assert seq[ends[0]]["origin"] == item["start"]
            snapshot = features(i, seq, prices, pool, ids)
            for j in ends:
                if j not in blocks:
                    rows = features(j, seq, prices, pool, ids)
                    blocks[j] = list(training(seq[j]["origin"], rows, pool, labels))
            variants = item["variants"]
            for width, count in ((0, 1), (1, 36), (6, 31), (12, 25)):
                assert len(variants[str(width)]) == count
                for pos, v in enumerate(variants[str(width)]):
                    remaining = ends[:pos] + ends[pos + width :]
                    refit_check(
                        [blocks[j] for j in remaining], snapshot, targets, v, pool
                    )
            for k in targets:
                assert variants["0"][0]["risk"][k] == r["rows"][k]["scores"]["P"]
                row = ledger.pop((t, k))
                flags = assess(k, variants, row["sensitivity"])
                assert flags == row["actions"]
                moves[t][k] = {"actions": flags}
    assert not ledger
    assert expected == {t: set(d) for t, d in z["fits"].items()}
    verify_stats(z, g, labels, moves)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_omit_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    split = read(SPLIT)["publication_proxy"]
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for stage, g in panel.items():
        verify(
            stage,
            g,
            doc["publication_proxy"][stage],
            split[stage]["forecasts"],
            dates,
            prices,
        )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
