"""Independent check of both rankings on common eligible pairs and all forecasts."""

from itertools import permutations
from math import prod
from statistics import mean

import numpy as np
import pytest

from tests.analysis.test_city_resale_chainbias_replay import check_metrics
from tests.analysis.test_city_resale_citybank_replay import LAST as PARENT
from tests.analysis.test_city_resale_citybank_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables

LAST = "city-resale-bankwithin-20261216-v1.json"
SHA = "4a4da4b7c0fa9782fd902abb40c85ce43c24171e767010500a396c3430850a63"


def stats(q, rows):
    mat = np.array([v if v is not None else [np.nan] * 3 for v in rows])
    n = len(mat)
    s = np.random.default_rng(20261216).integers(n, size=(4000, -(-n // 12)))
    idx = np.hstack([a[:, None] + range(12) for a in s.T])[:, :n] % n
    ok = np.isfinite(mat[idx, 0]).any(axis=1)
    assert q["months"] == np.isfinite(mat[:, 0]).sum() and q["empty"] == sum(~ok)
    assert np.allclose(q["mean"], np.nanmean(mat, axis=0))
    draws = np.nanmean(mat[idx[ok]], axis=1)
    assert np.allclose(q["ci"], np.percentile(draws, [2.5, 97.5], axis=0))


def mechanism(m, book):
    for part in ("all", "late", *m["leave"]):
        matrix = []
        for t, rows in book.items():
            if part != "all" and t < "2022-01":
                continue
            batch = [(old, v) for i, j, old, v in rows if part not in (i, j)]
            current = [v for _, v in batch]
            stale = [u * v for u, v in batch]
            rev = [v for u, v in batch if u < 0]
            vals = {
                "current": np.mean(current, axis=0) if current else None,
                "old": np.mean(stale, axis=0) if stale else None,
                "difference": np.mean(np.subtract(current, stale), axis=0)
                if current
                else None,
                "flipped": np.mean(rev, axis=0) if rev else None,
            }
            if part == "all":
                r = m["months"][t]
                assert r["n"] == len(batch) and r["flips"] == len(rev)
                for k, v in vals.items():
                    assert r[k] is None if v is None else np.allclose(r[k], v)
            matrix.append(vals)
        if part in m["leave"]:
            stats(m["leave"][part], [r["difference"] for r in matrix])
        if part in ("all", "late", "北京"):
            for k, q in m["stats"]["others" if part == "北京" else part].items():
                stats(q, [r[k] for r in matrix])


def check(g, z, quotes, dates, prices, lag):
    calls, labels, book, history, changes = {}, {}, {}, {}, {}
    for w in g["windows"]:
        t = w["origin"]
        assert (
            ix(t) - lag
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        q = quotes[t]
        if q:
            assert q["last"] < w["issued_on"]
        v = {k: sum(r[1]) for k, r in q["votes"].items()} if q else {}
        prev, old = history.get(ix(t) - 12, (None, {}))
        history[ix(t)] = (t, v)
        book[t] = []
        signs = {}
        values = {}
        for k, r in w["cities"].items():
            a = calls[t, k] = r["forecast_pct"]["A"]
            y = labels[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            values[k] = np.array([y, y - a, sign(y)])
            if sign(a) and k in old and k in v:
                signs[k] = sign(a)
        for i, j in permutations(signs, 2):
            if signs[i] == signs[j] and v[i] > v[j] and old[i] != old[j]:
                book[t].append((i, j, sign(old[i] - old[j]), values[i] - values[j]))
        for k, h in signs.items():
            peers = [
                j
                for j, s in signs.items()
                if s == h and old[j] != old[k] and v[j] != v[k]
            ]
            if peers:
                x, y = [mean(sign(src[k] - src[j]) for j in peers) for src in (v, old)]
                changes.setdefault(t, [prev, {}])[1][k] = {
                    "n": len(peers),
                    "local": x * 0.6,
                    "overall": y * 0.6,
                }
    assert z["corrections"] == changes
    mechanism(z["mechanism"], book)
    for name, q in z["results"].items():
        seq = g["windows"] if name == "primary" else g["windows"][19:]
        keys = g["groups"][name]
        check_metrics(q, keys, seq, calls, labels, changes)
        batch = [
            (w["origin"], k) for w in seq if w["origin"] >= "2022-01" for k in keys
        ]
        for arm, key in (("P", "local"), ("D", "overall")):
            vals = []
            for t, k in batch:
                f = calls[t, k]
                a = f + changes.get(t, [None, {}])[1].get(k, {}).get(key, 0)
                if not sign(a):
                    a = f
                y = labels[t, k]
                vals.append(
                    [
                        sign(a) == sign(y),
                        abs(a - y),
                        abs(a - y) - abs(f - y) if sign(f) != sign(y) else 0,
                    ]
                )
            hits, err, wrong = map(sum, zip(*vals, strict=True))
            assert hits == q["late"]["scores"][arm]["hits"]
            assert err / len(vals) == pytest.approx(q["late"]["scores"][arm]["mae_pp"])
            assert wrong == pytest.approx(q["late"]["wrong_delta"][arm], abs=1e-10)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_bankwithin():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read(PARENT)["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        check(
            base[s], doc["publication_proxy"][s], prior[s]["quotes"], dates, prices, lag
        )
