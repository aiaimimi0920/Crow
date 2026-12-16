"""Independent frozen-input replay for bondresidual."""

import json
from collections import defaultdict
from math import prod

import numpy as np
import pytest

from tests.analysis.test_city_resale_chainbias_replay import check_metrics
from tests.analysis.test_city_resale_depositcurve_replay import checked, extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_localbond_replay import LAST as PARENT
from tests.analysis.test_city_resale_localbond_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_localbond_replay import SOURCE, panel

LAST = "city-resale-bondresidual-20261216-v1.json"
SHA = "124795d624baf8142f7ca573ed3108a52b7047f23aee0f033863c53afedda421"


def contrast(rows, allowed, h):
    groups = defaultdict(list)
    for k, (province, side, a, y) in rows.items():
        if side and allowed(k, province) and (not h or sign(a) == h):
            groups[side, province].append([y, a, y - a, y - a / 2])
    by = {
        s: [np.mean(v, axis=0) for (r, _), v in groups.items() if s == r]
        for s in (-1, 1)
    }
    if not by[1] or not by[-1]:
        return None
    return np.mean(by[1], axis=0) - np.mean(by[-1], axis=0)


def verify_decomposition(z, book):
    def all_cities(k, p):
        return True

    assert z["monthly"].keys() == book.keys()
    for key in ("raw", "matched"):
        vals = []
        for t, rows in book.items():
            variants = [
                contrast(rows, all_cities, h)
                for h in ((0,) if key == "raw" else (-1, 1))
            ]
            usable = [v for v in variants if v is not None]
            v = z["monthly"][t][key]
            if usable:
                arr = np.mean(usable, axis=0)
                np.testing.assert_allclose(arr, v, atol=1e-12)
                vals.append(arr)
            else:
                assert v is None
                vals.append([np.nan] * 4)
        for tag in ("all", "late"):
            mat = np.array(
                [
                    v
                    for t, v in zip(book, vals, strict=True)
                    if tag == "all" or t >= "2022-01"
                ]
            )
            n = len(mat)
            starts = np.random.default_rng(20261216).integers(
                0, n, (4000, (n + 11) // 12)
            )
            ids = np.concatenate(
                [(s[:, None] + range(12)) % n for s in starts.T], axis=1
            )[:, :n]
            draws = mat[ids]
            valid = np.isfinite(draws[:, :, 0]).any(axis=1)
            q = z["stats"][tag][key]
            assert (
                q["empty"] == sum(~valid)
                and q["n"] == n
                and q["months"] == np.isfinite(mat[:, 0]).sum()
            )
            np.testing.assert_allclose(q["mean"], np.nanmean(mat, axis=0), atol=1e-12)
            np.testing.assert_allclose(
                q["ci"],
                np.percentile(np.nanmean(draws[valid], axis=1), [2.5, 97.5], axis=0),
                atol=1e-12,
            )


def check_support(q, book, keys, edits):
    for tag in ("early", "late"):
        layers = defaultdict(list)
        for t, rows in book.items():
            if (t < "2022-01") != (tag == "early"):
                continue
            for k, (_, s, a, y) in rows.items():
                if k not in keys:
                    continue
                delta = edits.get(t, [None, {}])[1].get(k)
                h = sign(a)
                p = sign(a + delta["local"]) if delta else h
                if not p:
                    p = h
                record = (ix(t), k, h, p, sign(y))
                layers["visible"].append(record)
                if s:
                    layers["extreme"].append(record)
                if delta:
                    layers["trained"].append(record)
                if h != p:
                    layers["cross"].append(record)
        for key, z in q[tag].items():
            events = layers[key]
            possible = [(m, k) for m, k, h, p, y in events if h * y < 0]
            kept = []
            for m, k in possible:
                if all(j != k or abs(u - m) >= 6 for u, j in kept):
                    kept.append((m, k))
            assert z.get("n", 0) == len(events)
            assert z.get("saved", 0) == sum(y == p != h for m, k, h, p, y in events)
            assert z.get("lost", 0) == sum(y == h != p for m, k, h, p, y in events)
            assert z.get("possible", 0) == len(possible) and z.get("spaced", 0) == len(
                kept
            )


def check(g, z, regions, prices, dates, lag, data):
    truth, calls, edits, book, cache = {}, {}, {}, {}, {}
    prov = {k: p for p, keys in regions.items() for k in keys}
    before = []
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        signals = panel(data["closes_1e4"], w["issued_on"])
        grades = dict(zip(data["columns"], signals.get("side", []), strict=False))
        periods = [
            u
            for u in before
            if ix(u) + 6 < m
            and max(dates[j] for j in range(ix(u) + 1, ix(u) + 7)) < w["issued_on"]
        ][-12:]
        before.append(t)
        moves = {}
        for k, r in w["cities"].items():
            y = truth[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            a = calls[t, k] = r["forecast_pct"]["A"]
            p = prov[k]
            if p not in grades:
                continue
            s = grades[p]
            book.setdefault(t, {})[k] = (p, s, a, y)
            if not s or not sign(a):
                continue
            training = []
            for u in periods:
                if u not in book:
                    continue
                if (u, p) not in cache:
                    cache[u, p] = contrast(
                        book[u],
                        lambda j, b, exclude=p: (
                            b != exclude and j not in g["groups"]["primary"]
                        ),
                        0,
                    )
                if cache[u, p] is not None:
                    training.append(cache[u, p])
            if len(training) < 3:
                continue
            vals = np.median(training, axis=0) * s / 4
            moves[k] = {
                "local": float(vals[2]),
                "overall": float(vals[0]),
                "n": len(training),
            }
        if moves:
            edits[t] = [periods[-1], moves]
            last, deltas = z["corrections"][t]
            assert last == periods[-1] and moves.keys() == deltas.keys()
            for k, info in moves.items():
                assert deltas[k] == pytest.approx(info, abs=1e-12)
    assert edits.keys() == z["corrections"].keys()
    verify_decomposition(z["mechanism"], book)
    for name, q in z["results"].items():
        keys = g["groups"][name]
        seq = g["windows"] if name == "primary" else g["windows"][19:]
        check_metrics(q, keys, seq, calls, truth, edits)
        check_support(q["support"], book, keys, edits)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_bondresidual():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    regions = read("city-resale-ridership-source-20261214-v1.json")["regions"]
    data = json.loads(checked(SOURCE, doc))
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        check(base[s], doc["publication_proxy"][s], regions, prices, dates, lag, data)
