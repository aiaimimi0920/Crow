"""Second implementation: enumerate past vintages and recompute each paired draw."""

from collections import defaultdict
from math import prod
from statistics import median

import numpy as np
import pytest

from tests.analysis.test_city_resale_chainbox_replay import LAST as BOX
from tests.analysis.test_city_resale_chainfade_replay import LAST as PARENT
from tests.analysis.test_city_resale_chainfade_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables

LAST = "city-resale-chainbias-20261216-v1.json"
SHA = "6a275a0301e426e67fb8696d4f01e61a0bb0ca629e193103f1b054c97782caa0"


def donors(groups, k):
    for name, n in (("donors", 3), ("market16", 2)):
        pool = sorted(groups[name])
        if k in pool:
            return tuple(j for i, j in enumerate(pool) if (i - pool.index(k)) % n)
    return tuple(groups["donors"])


def rebuild(g, z, data, prices, dates, lag):
    groups = g["groups"]
    pools = {k: donors(groups, k) for k in groups["joint"] + groups["market16"]}
    calls, labels, states, cache = {}, {}, {}, {}
    past = []
    result = {}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        block = data.get(w["reference_month"], {})
        matured = [
            u
            for u in past
            if ix(u) + 6 < m
            and max(dates[j] for j in range(ix(u) + 1, ix(u) + 7)) < w["issued_on"]
        ][-36:]
        moves = {}
        for k, c in w["cities"].items():
            labels[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            calls[t, k] = a = c["forecast_pct"]["A"]
            if not block.get(k) or not sign(a):
                continue

            def vote(x):
                lo, hi = x["joint"]
                return 1 if lo > 1e-12 else (-1 if hi < -1e-12 else 0)

            key = states[t, k] = (sign(a), vote(block[k][0]), vote(block[k][1]))
            if len(matured) < 36:
                continue
            same, wide = [], []
            for u in matured:
                pair = u, pools[k]
                if pair not in cache:
                    by = defaultdict(list)
                    for j in pools[k]:
                        assert (
                            j not in groups["primary"] + groups["external"] and j != k
                        )
                        if (u, j) in states:
                            v = states[u, j]
                            for tag in (v, v[:1]):
                                by[tag].append(labels[u, j] - calls[u, j])
                    cache[pair] = {s: median(v) for s, v in by.items()}
                bucket = cache[pair]
                if key in bucket:
                    same.append(bucket[key])
                if key[:1] in bucket:
                    wide.append(bucket[key[:1]])
            if len(same) >= 6:
                moves[k] = {
                    "local": median(same) * 0.5,
                    "overall": median(wide) * 0.5,
                    "n": len(same),
                    "wide": len(wide),
                }
        if moves:
            result[t] = [matured[-1], moves]
        if block:
            past.append(t)
    assert result == z["corrections"]
    return calls, labels


def check_metrics(z, keys, seq, calls, labels, corrections):
    monthly = []
    for w in seq:
        t = w["origin"]
        changes = corrections.get(t, [None, {}])[1]
        cells = []
        for k in keys:
            a = calls[t, k]
            y = labels[t, k]
            v = changes.get(k, {})
            p = a + v.get("local", 0)
            d = a + v.get("overall", 0)
            if sign(p) == 0:
                p = a
            if sign(d) == 0:
                d = a
            f = [
                a,
                p,
                a if sign(a) == sign(p) else -a,
                p if sign(a) == sign(p) else -p,
                d,
            ]
            cells.append(
                [
                    [
                        sign(x) == sign(y),
                        abs(x - y),
                        sign(x) != 0,
                        sign(x) != sign(a),
                        bool(v),
                    ]
                    for x in f
                ]
            )
        monthly.append(cells)
    x = np.array(monthly)
    outside = [
        not any(
            j // 12 in (2014, 2018, 2021) or ix("2023-05") <= j <= ix("2023-08")
            for j in range(ix(w["origin"]) - 5, ix(w["origin"]) + 6)
        )
        for w in seq
    ]
    for part, b in (
        ("all", x),
        ("recent", x[-70:]),
        ("outside", x[outside]),
        ("no_beijing", x[:, [k != "北京" for k in keys]]),
    ):
        c = b.reshape(-1, 5, 5)
        misses = c[c[:, 0, 0] == 0]
        q = z[part]
        assert q["adjustable"] == c[:, 0, 4].sum() and q["n"] == len(c)
        for i, k in enumerate("APBCD"):
            r = q["scores"][k]
            assert (
                r["hits"] == c[:, i, 0].sum() and r["directional_n"] == c[:, i, 2].sum()
            )
            assert r["mae_pp"] == pytest.approx(c[:, i, 1].mean(), abs=1e-12)
            if i:
                assert q["wrong_delta"][k] == pytest.approx(
                    (misses[:, i, 1] - misses[:, 0, 1]).sum(), abs=1e-9
                )
            if k in "PD":
                assert q["changes"][k] == c[:, i, 3].sum()
    n = len(x)
    rng = np.random.default_rng(20261216)
    starts = rng.integers(0, n, (4000, (n + 11) // 12))
    samples = np.concatenate([(s[:, None] + range(12)) % n for s in starts.T], axis=1)[
        :, :n
    ]
    for name, i, j in [("PA", 1, 0), ("PD", 1, 4), ("CA", 3, 0)]:
        entry = z["pairs"][name]
        diff = x[:, :, i, :2] - x[:, :, j, :2]
        diff[:, :, 1] *= -1
        years = defaultdict(int)
        for w, row in zip(seq, diff, strict=True):
            years[w["origin"][:4]] += int(row[:, 0].sum())
        assert entry["net"] == sum(years.values())
        assert entry["drop_year"] == sum(years.values()) - max(years.values())
        means = diff.mean(axis=1)
        np.testing.assert_allclose(means.mean(axis=0), entry["mean"], atol=1e-12)
        ci = np.percentile(means[samples].mean(axis=1), [2.5, 97.5], axis=0)
        np.testing.assert_allclose(ci, entry["ci"], atol=1e-12)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_chainbias():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    data = read(BOX)["log_bounds"]
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        z = doc["publication_proxy"][s]
        g = base[s]
        calls, labels = rebuild(g, z, data, prices, dates, lag)
        for name, out in z["results"].items():
            seq = g["windows"][0 if name == "primary" else 19 :]
            check_metrics(out, g["groups"][name], seq, calls, labels, z["corrections"])
