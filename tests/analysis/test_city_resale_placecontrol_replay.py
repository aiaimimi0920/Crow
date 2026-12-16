"""Independent frozen-input replay for placecontrol."""

from collections import Counter, defaultdict
from itertools import combinations
from math import comb, prod
from statistics import fmean

import numpy as np
import pytest

from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_depositplace_replay import CENTRES
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats
from tests.analysis.test_city_resale_placepool_replay import LAST as PARENT
from tests.analysis.test_city_resale_placepool_replay import SHA as PARENT_SHA

LAST = "city-resale-placecontrol-20261216-v1.json"
SHA = "b758fda705129b124aa28cc97fb3f87735795abdf6013c54c08007544598670b"


def alternatives(vals, peers, pool, small):
    sums = np.zeros(1)
    for is_simple in (True, False):
        n = sum((k in small) == is_simple for k in peers)
        if n == 0:
            continue
        vs = [vals[k] for k in pool if (k in small) == is_simple]
        ids = np.asarray(list(combinations(range(len(vs)), n)))
        assert len(ids) == comb(len(vs), n) > 0
        sums = np.add.outer(sums, np.asarray(vs)[ids].sum(axis=1)).ravel()
    return sums


def rebuild(group, small, vals, ticks):
    active = {k for k in vals if sign(vals[k])}
    left = active.intersection(group, CENTRES)
    right = active.intersection(group) - CENTRES
    if not left or not right:
        return
    top = 4 * max(len(left), len(right))
    plan = {}
    for k in left | right:
        peers = right if k in left else left
        w = len(peers) / top
        plan[k] = (1 - w) * vals[k] + w * fmean(vals[j] for j in peers)
    cancelled = any(not sign(x) for x in plan.values())
    for k in left | right:
        peers = right if k in left else left
        pool = {j for j in active - set(group) if (j in CENTRES) != (k in CENTRES)}
        a = vals[k]
        local = plan[k] if not cancelled else a
        zero = (1 - len(peers) / top) * a if not cancelled else a
        y = (
            np.array([a])
            if cancelled
            else zero + alternatives(vals, peers, pool, small) / top
        )
        away = fmean(y)
        l = sign(local) * sign(a) < 0
        m = sign(away) * sign(a) < 0
        c = sign(ticks[k] - 1000) == -sign(a)
        flag = ("BCD" if m and l else "PB" if l else "C" if m else "") if c else ""
        meta = {
            "near": l,
            "far": m,
            "confirms": c,
            "n": len(peers),
            "denom": top,
            "cancelled": cancelled,
            "actions": flag,
            "draws": len(y),
            "local": local,
            "zero": zero,
            "away": away,
        }
        yield k, meta, y


def verify_size(out, keys, seq, losses, calls, truth):
    monthly = []
    wrong = []
    for w in seq:
        t = w["origin"]
        values = np.stack([losses[t, k] for k in keys])
        monthly.append(values.mean(axis=0))
        wrong.append(
            values[[sign(calls[t, k]) != sign(truth[t, k]) for k in keys]].sum(axis=0)
        )
    n = len(seq)
    x = np.array(monthly)
    outside = [
        not any(
            j // 12 in (2014, 2018, 2021) or ix("2023-05") <= j <= ix("2023-08")
            for j in range(ix(w["origin"]) - 5, ix(w["origin"]) + 6)
        )
        for w in seq
    ]
    for part, ids in (
        ("all", slice(None)),
        ("recent", slice(-70, None)),
        ("outside", outside),
        ("late", [w["origin"] >= "2019-10" for w in seq]),
    ):
        for j, k in enumerate("ALZME"):
            ref = out["parts"][part][k]
            assert ref["mae"] == pytest.approx(x[ids, j].mean(), abs=1e-11)
            assert ref["wrong"] == pytest.approx(
                np.array(wrong)[ids, j].sum(), abs=1e-8
            )
    starts = np.random.default_rng(20261216).integers(0, n, (4000, (n + 11) // 12))
    samples = np.concatenate([(s[:, None] + range(12)) % n for s in starts.T], axis=1)[
        :, :n
    ]
    means = x[samples].mean(axis=1)
    for j, k in enumerate("ALZME"):
        if k != "L":
            np.testing.assert_allclose(
                np.percentile(means[:, j] - means[:, 1], [2.5, 97.5]),
                out["ci"][k],
                atol=1e-12,
            )


def check(g, z, regions, prices, dates, lag):
    truth, calls, losses, moves = {}, {}, {}, {}
    valid = set()
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        vals = {}
        for k, r in w["cities"].items():
            truth[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            vals[k] = calls[t, k] = r["forecast_pct"]["A"]
            losses[t, k] = [abs(truth[t, k] - vals[k])] * 5
        if t < "2013-05" or any(len(prices[j]) < 68 for j in range(m - 5, m + 1)):
            continue
        valid.add(t)
        members = set()
        for group in regions.values():
            for k, meta, y in rebuild(group, g["groups"]["market16"], vals, prices[m]):
                members.add(k)
                assert z["plans"][t][k] == pytest.approx(meta, abs=1e-11)
                if meta["near"] or meta["far"]:
                    moves.setdefault(t, {})[k] = meta
                a = vals[k]

                def risk(x, a=a, outcome=truth[t, k]):
                    b = np.where(np.abs(x) <= 1e-10, a, sign(a) * np.abs(x))
                    return float(np.mean(np.abs(b - outcome)))

                losses[t, k] = [
                    risk(v) for v in (a, meta["local"], meta["zero"], meta["away"], y)
                ]
        assert members == z["plans"][t].keys()
    assert valid == z["plans"].keys()
    assert moves.keys() == z["rows"].keys()
    for t, batch in moves.items():
        assert batch.keys() == z["rows"][t].keys()
        for k, r in batch.items():
            assert z["rows"][t][k] == pytest.approx(r, abs=1e-11)
    verify_stats(z, g, truth, moves)
    for name, q in z["signal"].items():
        keys = g["groups"][name]
        seq = g["windows"] if name == "primary" else g["windows"][19:]
        verify_size(q["size"], keys, seq, losses, calls, truth)
        bins = defaultdict(Counter)
        for t, batch in moves.items():
            for k, r in batch.items():
                if k in keys and r["near"]:
                    h = sign(calls[t, k])
                    outcome = sign(truth[t, k])
                    tag = ":".join(map(str, (h, int(r["confirms"]), int(r["far"]))))
                    bins[tag][
                        "flat" if not outcome else "lost" if h == outcome else "saved"
                    ] += 1
        assert q["contrasts"]["cells"] == bins
        assert q["contrasts"]["ceiling"] == sum(
            max(0, v["saved"] - v["lost"]) for v in bins.values()
        )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_placecontrol():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    regions = read("city-resale-ridership-source-20261214-v1.json")["regions"]
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        check(base[s], doc["publication_proxy"][s], regions, prices, dates, lag)
