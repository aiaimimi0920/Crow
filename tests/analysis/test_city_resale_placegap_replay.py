"""Independent frozen-input replay for placegap."""

from collections import Counter, defaultdict
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_chainbias_replay import check_metrics
from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_placepair_replay import LAST as PARENT
from tests.analysis.test_city_resale_placepair_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_placepair_replay import recompute

LAST = "city-resale-placegap-20261216-v1.json"
SHA = "34d77fc10235894da6c4b07284eab1586843b39255bec2e85a1ee756ba0374f3"


def adjust(pairs, regions, past, vals):
    result = {}
    for cities in regions.values():
        peers = defaultdict(list)
        for k, r, _ in pairs:
            if k in cities:
                assert r in cities
                peers[r].append(k)
                peers[k].append(r)
        if not peers:
            continue
        n = max(map(len, peers.values()))
        for name in ("local", "overall"):
            diff = {k: ((past[k] if name == "local" else 0) - vals[k]) for k in peers}
            increments = {
                k: (len(js) * diff[k] - fsum(diff[j] for j in js)) / (4 * n)
                for k, js in peers.items()
            }
            assert abs(sum(increments.values())) < 1e-10
            ok = all(sign(vals[k] + v) != 0 for k, v in increments.items())
            for k, v in increments.items():
                result.setdefault(k, {})[name] = v if ok else 0.0
    return result


def verify(g, z, regions, prices, dates, lag, ref):
    labels, calls, edits, corrected, allpairs = {}, {}, {}, {}, {}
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
            corrected[t, k] = {a: vals[k] for a in "APD"}
        if t < "2013-05" or any(len(prices[j]) < 68 for j in range(m - 5, m + 1)):
            continue
        paths = {k: [prices[j][k] for j in range(m - 5, m + 1)] for k in vals}
        _, pairs = recompute(paths, vals, regions)
        if not pairs:
            continue
        allpairs[t] = pairs
        past = {k: (prod(path) - 10**18) / 10**16 for k, path in paths.items()}
        offsets = adjust(pairs, regions, past, vals)
        edits[t] = [None, offsets]
        submitted = z["corrections"][t][1]
        assert offsets.keys() == submitted.keys()
        for k, d in offsets.items():
            assert d == pytest.approx(submitted[k], abs=1e-12)
            corrected[t, k].update(P=vals[k] + d["local"], D=vals[k] + d["overall"])
    assert allpairs == ref["pairs"] and edits.keys() == z["corrections"].keys()
    for name, q in z["results"].items():
        keys = g["groups"][name]
        seq = g["windows"] if name == "primary" else g["windows"][19:]
        check_metrics(q, keys, seq, calls, labels, edits)
        changed = Counter()
        for i, v in corrected.items():
            if i[1] in keys and sign(v["P"]) != sign(v["A"]):
                h = sign(labels[i]) * sign(v["P"])
                changed[["lost", "flat", "saved"][h + 1]] += 1
        assert changed == q["gap"]["changes"]
        for a in "APD":
            residual = {i: v[a] - labels[i] for i, v in corrected.items()}
            errs = [
                abs(residual[t, k] - residual[t, r])
                for t, ps in allpairs.items()
                for k, r, _ in ps
                if k in keys
            ]
            assert len(errs) == q["gap"]["n"]
            assert fsum(errs) / len(errs) == pytest.approx(
                q["gap"]["mae"][a], abs=1e-12
            )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_placegap():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    regions = read("city-resale-ridership-source-20261214-v1.json")["regions"]
    prior = read(PARENT)["publication_proxy"]
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        verify(
            base[s], doc["publication_proxy"][s], regions, prices, dates, lag, prior[s]
        )
