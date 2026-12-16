"""Independent product-space relaxation, timing and upper-bound certificates."""

from collections import Counter, defaultdict
from math import exp, log, prod

import numpy as np
import pytest

from tests.analysis.test_city_resale_bearlimit_replay import LAST as PARENT
from tests.analysis.test_city_resale_bearlimit_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-chainbox-20261216-v1.json"
SHA = "8e4dcaa5992ae33b2e9700c4d0ece91bfae6416593311ee5f64c9ff7ea3b16b9"


def relax(window):
    """Price ratios by path length, without logs or all-pairs elimination."""
    n = len(window)
    dist = np.full((n, 3, 25), np.inf)
    dist[:, [0, 1, 2], [18, 21, 24]] = 1
    for _ in range(25):
        before = dist.copy()
        for step, col in [(12, 1), (1, 0)]:
            v = window[:, None, step - 1 :, col] * 2
            dist[:, :, step:] = np.minimum(
                dist[:, :, step:], before[:, :, :-step] * (v + 1) / 2000
            )
            dist[:, :, :-step] = np.minimum(
                dist[:, :, :-step], before[:, :, step:] * 2000 / (v - 1)
            )
    bad = (before > dist * (1 + 1e-12)).any(axis=(1, 2))
    return dist, bad


def verify_bounds(read, prices, saved):
    quotes = defaultdict(dict)
    for name in ("dual-source", "reference"):
        for r in read(f"city-resale-{name}-20261213-v1.json")["sources"]:
            quotes[ix(r["observation_month"])].update(r["ticks"])
    fixes = read("city-resale-repair-20261214-v1.json")["tables"]["III"]["changes"]
    quotes[ix("2015-09")] = {k: v["cn"] for k, v in fixes.items()}
    keys = sorted(quotes[min(quotes)])
    assert len(keys) == 68 and set(saved) == set(
        range(min(quotes) + 23, max(quotes) + 1)
    )
    for m, actual in saved.items():
        window = np.array(
            [[quotes[i][k][:2] for i in range(m - 23, m + 1)] for k in keys]
        )
        dist, bad = relax(window)
        assert sorted(actual) == keys
        for n, k in enumerate(keys):
            assert (actual[k] is None) == bad[n]
            if bad[n]:
                continue
            for j, (a, b) in enumerate([(0, 1), (1, 2), (0, 2)]):
                v = actual[k][j]
                ticks = [prices[i][k] for i in range(m - 5 + a * 3, m - 5 + b * 3)]
                x = prod(ticks) - 1000 ** len(ticks)
                assert v["plain"] == sign(x)
                for side, h in enumerate([-1, 1]):
                    box = prod((2 * u + h) / 2000 for u in ticks)
                    bound = (
                        dist[n, a, 18 + b * 3] if side else 1 / dist[n, b, 18 + a * 3]
                    )
                    assert abs(exp(v["box"][side]) - box) < 1e-13
                    assert abs(v["joint"][side] - log(bound)) < 1e-13


def vote(interval):
    return int(interval[0] > 1e-12) - int(interval[1] < -1e-12)


def classify(data, m, k, j):
    if m not in data:
        return "short"
    if data[m][k] is None:
        return "conflict"
    r = data[m][k][j]
    if vote(r["box"]):
        return "monthly"
    return "added" if vote(r["joint"]) else "uncertain"


def verify_proofs(v, old, name, keys, data, lag):
    rows = {}
    for i, r in enumerate(q for q in old["cases"] if q["city"] in keys):
        q = data[ix(r["origin"]) - lag][r["city"]]
        if q:
            rows[i] = dict(
                r, M=round(q[1]["box"][0], 12), Q=round(q[1]["joint"][0], 12)
            )
    assert list(rows) == v["retained"]
    matches = old["bounds"][name]["all"]["proofs"]["SRF"]["pairs"]
    pairs = [(rows[i], rows[j]) for i, j in matches if i in rows and j in rows]
    assert len(pairs) == v["pairs"]
    assert v["broken"] == {a: sum(i[a] > j[a] for i, j in pairs) for a in "MQ"}
    pool = list(rows.values())
    for f in ("SRF", "SRFM", "SRFQ"):
        proof = v["proofs"][f]
        seen = set()
        for i, j in proof["pairs"]:
            assert i not in seen and j not in seen and min(i, j) >= 0
            seen.update((i, j))
            assert pool[i]["net"] == 1 and pool[j]["net"] == -1
            assert all(pool[i][a] <= pool[j][a] for a in f)
        ids = set(proof["selected"])
        assert len(ids) == len(proof["selected"]) and ids <= set(range(len(pool)))
        assert proof["max_net"] == sum(r["net"] == 1 for r in pool) - len(
            proof["pairs"]
        )
        assert sum(pool[i]["net"] for i in ids) == proof["max_net"]
        for i in ids:
            assert all(
                j in ids or any(pool[i][a] > r[a] for a in f)
                for j, r in enumerate(pool)
            )


def verify_stage(g, z, old, data, lag, dates, prices):
    moves = {}
    labels = {}
    counts = {
        k: {a: Counter() for a in ("latest", "target", "miss", "bear_miss")}
        for k in z["signal"]
    }
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert t.endswith("-12") and ix(w["reference_month"]) == m
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        assert max(i for i, d in dates.items() if d <= w["issued_on"]) == m
        for k, c in w["cities"].items():
            h = sign(c["forecast_pct"]["A"])
            y = (
                prod(prices[i][k] for i in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            labels[t, k] = y
            for name, q in counts.items():
                if k not in g["groups"][name]:
                    continue
                q["latest"][classify(data, m, k, 1)] += 1
                cat = classify(data, ix(t) + 6, k, 2)
                q["target"][cat] += 1
                if sign(y) != h:
                    q["miss"][cat] += 1
                    if h == -1 and y > 1e-10:
                        q["bear_miss"][cat] += 1
            entry = data.get(m, {}).get(k)
            if not entry or sign(prices[m][k] - 1000) * h != -1:
                continue
            calls = ""
            for a, f in zip("PBC", ("joint", "box", "plain"), strict=True):
                signs = [r[f] if f == "plain" else vote(r[f]) for r in entry[:2]]
                if signs == [h, -h]:
                    calls += a
            if calls:
                if "P" in calls and "B" not in calls:
                    calls += "D"
                moves.setdefault(t, {})[k] = {
                    "month": w["reference_month"],
                    "actions": calls,
                }
    assert z["rows"] == moves
    verify_stats(z, g, labels, moves)
    for name, v in z["signal"].items():
        assert counts[name] == v["counts"]
        verify_proofs(v, old, name, g["groups"][name], data, lag)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_chainbox():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    data = {ix(m): v for m, v in doc["log_bounds"].items()}
    verify_bounds(read, prices, data)
    parent = read(PARENT)["publication_proxy"]
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        verify_stage(
            base[s], doc["publication_proxy"][s], parent[s], data, lag, dates, prices
        )
