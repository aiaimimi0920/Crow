"""Independent frozen-input replay for placepool."""

from collections import Counter, defaultdict
from math import fsum, prod

import numpy as np
import pytest

from tests.analysis.test_city_resale_chainbias_replay import check_metrics
from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_depositplace_replay import CENTRES
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_placegap_replay import LAST as PARENT
from tests.analysis.test_city_resale_placegap_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_placegap_replay import adjust
from tests.analysis.test_city_resale_placepair_replay import recompute

LAST = "city-resale-placepool-20261216-v1.json"
SHA = "af4567c4c9c7ca604aecb878833307cb0acca994d44b28087deffb6bd6245057"


def amounts(regions, paths, vals):
    _, pairs = recompute(paths, vals, regions)
    before = adjust(pairs, regions, vals, vals)
    replies = defaultdict(dict)
    for k, v in before.items():
        replies[k]["S"] = v["overall"]
    for group in regions.values():
        members = [k for k in group if sign(vals[k])]
        for arm in ("local", "overall", "R", "U"):
            raw = {}
            peak = 0
            for k in members:
                diffs = []
                for j in members:
                    if k == j:
                        continue
                    if arm != "U" and (k in CENTRES) == (j in CENTRES):
                        continue
                    if arm in ("overall", "R") and (arm == "overall") != (
                        sign(vals[k]) == sign(vals[j])
                    ):
                        continue
                    diffs.append(vals[j] - vals[k])
                if diffs:
                    peak = max(peak, len(diffs))
                    raw[k] = fsum(diffs)
            changes = {k: v / (4 * peak) for k, v in raw.items()}
            keep = all(sign(vals[k] + v) for k, v in changes.items())
            for k, v in changes.items():
                replies[k][arm] = v if keep else 0
    return dict(replies)


def compare(z, keys, seq, values, labels):
    def outside(t):
        return not any(
            j // 12 in (2014, 2018, 2021) or ix("2023-05") <= j <= ix("2023-08")
            for j in range(ix(t) - 5, ix(t) + 6)
        )

    times = [w["origin"] for w in seq]
    for part, q in z["comparisons"].items():
        ids = [
            (t, k)
            for t in times
            for k in keys
            if {
                "all": True,
                "recent": t in times[-70:],
                "outside": outside(t),
                "no_beijing": k != "北京",
                "omit": not "2014-12" <= t[:7] <= "2016-04",
                "late": t >= "2019-10",
            }[part]
        ]
        assert q["n"] == len(ids)
        for arm in "PDRSU":
            diff = []
            changes = Counter()
            err = []
            hits = n = 0
            for i in ids:
                a = values[i]["A"]
                y = labels[i]
                p = values[i][arm]
                if sign(p) != sign(a):
                    changes[["lost", "flat", "saved"][1 + sign(y) * sign(p)]] += 1
                hits += sign(p) == sign(y)
                n += sign(p) != 0
                err.append(abs(y - p))
                if sign(a) != sign(y):
                    diff.append(abs(y - p) - abs(y - a))
            assert q["flips"][arm] == changes
            assert q["wrong_delta"][arm] == pytest.approx(fsum(diff), abs=1e-9)
            scores = q["scores"][arm]
            assert scores["hits"] == hits and scores["directional_n"] == n
            assert scores["mae_pp"] == pytest.approx(fsum(err) / len(ids), abs=1e-12)

    n = len(times)
    starts = np.random.default_rng(20261216).integers(0, n, (4000, (n + 11) // 12))
    samples = np.concatenate([(s[:, None] + range(12)) % n for s in starts.T], axis=1)[
        :, :n
    ]
    for pair in ("SA", "SD", "UA", "RA", "PU"):
        a, b = pair
        years = Counter()
        data = []
        for t in times:
            net = 0
            delta = []
            for k in keys:
                v = values[t, k]
                y = labels[t, k]
                net += int(sign(v[a]) == sign(y)) - int(sign(v[b]) == sign(y))
                delta.append(abs(v[b] - y) - abs(v[a] - y))
            years[t[:4]] += net
            data.append([net / len(keys), fsum(delta) / len(keys)])
        v = z["pairs"][pair]
        assert v["net"] == sum(years.values())
        assert v["drop_year"] == sum(years.values()) - max(years.values())
        np.testing.assert_allclose(
            np.percentile(np.array(data)[samples].mean(axis=1), [2.5, 97.5], axis=0),
            v["ci"],
            atol=1e-12,
        )


def check(g, z, regions, prices, dates, lag):
    labels, calls, edits, corrected = {}, {}, {}, {}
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
            labels[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            vals[k] = calls[t, k] = r["forecast_pct"]["A"]
            corrected[t, k] = {a: vals[k] for a in "APDRSU"}
        if t < "2013-05" or any(len(prices[j]) < 68 for j in range(m - 5, m + 1)):
            continue
        paths = {k: [prices[j][k] for j in range(m - 5, m + 1)] for k in vals}
        offsets = amounts(regions, paths, vals)
        submitted = z["corrections"][t]
        assert offsets.keys() == submitted.keys()
        edits[t] = [None, {}]
        for k, d in offsets.items():
            assert d == pytest.approx(submitted[k], abs=1e-12)
            if "local" in d:
                edits[t][1][k] = {"local": d["local"], "overall": d.get("overall", 0)}
            for a, b in zip("PDRSU", ("local", "overall", "R", "S", "U"), strict=True):
                corrected[t, k][a] += d.get(b, 0)
    assert edits.keys() == z["corrections"].keys()
    for name, q in z["results"].items():
        keys = g["groups"][name]
        seq = g["windows"] if name == "primary" else g["windows"][19:]
        check_metrics(q, keys, seq, calls, labels, edits)
        compare(q, keys, seq, corrected, labels)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_placepool():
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
