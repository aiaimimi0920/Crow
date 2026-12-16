"""Peer-by-peer verification of component scores and likelihood gradients."""

from collections import defaultdict
from math import exp, fsum, prod

import numpy as np
import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathgap_replay import LAST as PARENT
from tests.analysis.test_city_resale_pathgap_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_pathquota_replay import cohorts
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-pathsplit-20261216-v1.json"
SHA = "b737adee7ab3de9d7329f28d47db0bc52e36918a72505f89dccffd11b083ae75"


def features(i, seq, prices, pool, ids):
    w = seq[i]
    m = ix(w["reference_month"])
    vectors = {}
    flags = {}
    for k in [*pool, *ids]:
        a = w["cities"][k]["forecast_pct"]["A"]
        b = seq[i - 1]["cities"][k]["forecast_pct"]["A"]
        x, y, z = [prices[q][k] - 1000 for q in range(m - 2, m + 1)]
        v = np.array([a, a - b, z, (x + y + z) / 3, (2 * z - x - y) / 2])
        vectors[k] = v / (abs(v) + 2)
        flags[k] = [
            int(sign(a) > 0),
            int(z > 0),
            int(sign(a) > 0) - int(sign(b) > 0),
            int(z > 0) - int(y > 0),
        ]
    rows = {}
    for k, own in vectors.items():
        members = [j for j in pool if j != k]
        peers = [j for j in members if flags[j][0]]
        if not flags[k][0] or not peers:
            continue
        d = np.mean([own - vectors[j] for j in peers], axis=0)
        market = np.mean([flags[j] for j in members], axis=0)
        rows[k] = (np.r_[1, own, d, market], peers)
    return rows


def pair_targets(t, k, peers, labels):
    y = int(sign(labels[t, k]) < 0)
    for j in peers:
        split = int((sign(labels[t, j]) < 0) != y)
        yield {"q": split, "B": y, ("c" if split else "b"): y}


def training(t, rows, pool, labels):
    ids = set(rows).intersection(pool)
    for k in sorted(ids):
        x, peers = rows[k]
        totals = defaultdict(list)
        for pair in pair_targets(t, k, peers, labels):
            for a, y in pair.items():
                totals[a].append(y)
        column = [(sum(totals[a]), len(totals[a])) for a in "qbcB"]
        yield x, np.array(column) / (len(ids) * len(peers))


def check_fit(blocks, model):
    assert sum(bool(b) for b in blocks) == model["months"]
    x, events = zip(*(r for b in blocks for r in b), strict=True)
    data = np.stack(x)
    for a, (yes, n) in zip("qbcB", np.stack(events).transpose(1, 2, 0), strict=True):
        beta = np.array(model["beta"][a])
        p = 1 / (1 + np.exp(-data @ beta))
        penalty = beta.copy()
        penalty[0] = 1 / (1 + exp(-beta[0])) - 0.5
        assert np.max(abs((yes - n * p) @ data - penalty)) < 2e-10
        ref = model["means"][a]
        if n.sum():
            assert abs(yes.sum() / n.sum() - ref) < 1e-12
        else:
            assert ref == (0.5 if a == "c" else None)


def scores(model, x):
    v = {a: 1 / (1 + exp(-x @ np.array(beta))) for a, beta in model["beta"].items()}
    common = (1 - v["q"]) * v["b"]
    v["P"] = common + v["q"] * v["c"]
    v["C"] = common + v["q"] / 2
    v["D"] = model["means"]["B"]
    return v


def losses(t, k, peers, labels, row, means):
    out = defaultdict(list)
    for pair in pair_targets(t, k, peers, labels):
        for a, pred in row["scores"].items():
            code = a if a in "qbc" else "B"
            if code not in pair:
                continue
            y = pair[code]
            out[a].append((y - pred) ** 2)
            if a in "qbc" and means[a] is not None:
                out["base" + a].append((y - means[a]) ** 2)
    return {a: (fsum(v) / len(peers), len(v) / len(peers)) for a, v in out.items()}


def risk_check(ref, stats, ids, start):
    for a in ["P", "B", "C", "D", "q", "b", "c", "baseq", "baseb", "basec"]:
        values = [
            r[a] for (i, k), r in stats.items() if k in ids and i >= start and a in r
        ]
        loss = fsum(x for x, _ in values)
        mass = fsum(n for _, n in values)
        base = a.startswith("base")
        assert abs(ref["baseline_weights" if base else "weights"][a[-1]] - mass) < 1e-8
        actual = ref["constant" if base else "brier"][a[-1]]
        if mass:
            assert abs(actual - loss / mass) < 1e-10
        else:
            assert actual is None


def verify(stage, g, z, dates, prices):
    seq = g["windows"]
    labels = {
        (w["origin"], k): (
            prod(prices[ix(w["origin"]) + j][k] for j in range(1, 7)) - 10**18
        )
        / 10**16
        for w in seq
        for k in w["cities"]
    }
    stats = {}
    moves = defaultdict(dict)
    expected = defaultdict(set)
    for name, ids, pool in cohorts(g["groups"]):
        assert not set(pool).intersection(
            ids + g["groups"]["primary"] + g["groups"]["external"]
        )
        blocks = {}
        for i, (w, r) in enumerate(zip(seq, z["forecasts"], strict=True)):
            t = w["origin"]
            assert r["origin"] == t
            m = ix(t) - (2 if stage == "initial" else 1)
            assert ix(w["reference_month"]) == m
            assert w["issued_on"] == (t if stage == "initial" else dates[m])
            assert max(dates[j] for j in range(m - 2, m + 1)) <= w["issued_on"]
            ends = [
                j
                for j in range(20, i)
                if ix(seq[j]["origin"]) + 6 < m
                and max(dates[ix(seq[j]["origin"]) + h] for h in range(1, 7))
                < w["issued_on"]
            ]
            assert r["last"] == (max(ends) if ends else None)
            if i < 20:
                assert not r["rows"] and not r["fits"]
                continue
            rows = features(i, seq, prices, pool, ids)
            blocks[i] = list(training(t, rows, pool, labels))
            batch = [blocks[j] for j in ends[-36:]]
            ready = (
                len(batch) == 36
                and sum(bool(x) for x in batch) >= 12
                and bool(set(rows).intersection(ids))
            )
            assert ready == (name in r["fits"])
            if not ready:
                continue
            model = r["fits"][name]
            check_fit(batch, model)
            for k in set(rows).intersection(ids):
                expected[t].add(k)
                x, peers = rows[k]
                row = r["rows"][k]
                assert row["fold"] == name
                pred = scores(model, x)
                for a, p in pred.items():
                    assert abs(p - row["scores"][a]) < 6e-13
                actions = "".join(a for a in "PBCD" if round(pred[a], 12) > 0.5)
                assert row["actions"] == actions
                stats[i, k] = losses(t, k, peers, labels, row, model["means"])
                moves[t][k] = row
    for r in z["forecasts"]:
        assert r["rows"].keys() == expected[r["origin"]]
    verify_stats(z, g, labels, moves)
    for group, ids in g["groups"].items():
        for scope, start in (("all", 0), ("recent", 105)):
            risk_check(z["risk"][group][scope], stats, set(ids), start)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_split_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    dates, prices = tables(read)
    for stage, g in panel.items():
        verify(stage, g, doc["publication_proxy"][stage], dates, prices)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
