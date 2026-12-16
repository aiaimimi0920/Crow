"""Enumerate each report's equal-size subsets instead of using combination counts."""

from collections import defaultdict
from itertools import combinations
from math import fsum, prod
from statistics import mean

import numpy as np
import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathvolume_replay import LAST as VOLUME
from tests.analysis.test_city_resale_pathvolume_replay import SHA as VOLUME_SHA
from tests.analysis.test_city_resale_pathvolume_replay import reports

LAST = "city-resale-pathdip-20261216-v1.json"
SHA = "36b04cc86a33405096d0f3e398fc72c9196b8f54609e9be2d6892f490bfc3b65"


def verify(blocks, ref):
    n = sum(len(v) for v in blocks)
    rises = sum(y == 1 for row in blocks for _, y, _ in row)
    assert (ref["n"], ref["months"], ref["rises"]) == (n, len(blocks), rises)
    auc = []
    cap = 0
    for row in blocks:
        high = [q for q, y, _ in row if y == 1]
        low = [q for q, y, _ in row if y != 1]
        if high and low:
            auc.append(mean((b > a) + 0.5 * (b == a) for a in high for b in low))
        cap += max([0] + [sum(y for x, y, _ in row if x <= cut) for cut, _, _ in row])
    assert ref["oracle_prefix"] == cap and ref["comparable"] == len(auc)
    assert ref["auc"] == (pytest.approx(mean(auc)) if auc else None)
    for a in "PBCD":
        dist = np.ones(1)
        picked = hits = 0
        differences = []
        for row in blocks:
            chosen = [y == 1 for _, y, flags in row if a in flags]
            picks = len(chosen)
            picked += picks
            hits += sum(chosen)
            possible = [
                sum(t) for t in combinations([y == 1 for _, y, _ in row], picks)
            ]
            differences.append(sum(chosen) - mean(possible))
            dist = np.convolve(dist, np.bincount(possible) / len(possible))
        arm = ref["arms"][a]
        assert (arm["picks"], arm["caught"]) == (picked, hits)
        assert arm["city_gain"] == pytest.approx(fsum(differences))
        assert arm["matched"] == pytest.approx(dist @ np.arange(len(dist)))
        if n:
            assert arm["tail"] == pytest.approx(sum(dist[hits:]))
            assert arm["pooled"] == pytest.approx(picked * rises / n)
            assert arm["drop_month"] == pytest.approx(
                min(fsum(differences) - v for v in differences)
            )
        else:
            assert arm["tail"] is arm["pooled"] is arm["drop_month"] is None


def decisions(table, w, data):
    if not table["matched"]:
        return {}
    source = data[table["kind"]][table["key"]]

    def value(x):
        return int(str(x).rstrip("%"))

    values = {k: tuple(map(value, source[k][-2:])) for k in table["votes"]}
    selected = {}
    for k in table["matched"]:
        if w["cities"][k]["forecast_pct"]["A"] >= 0:
            continue
        m, y = values[k]
        peers = sorted(x for j, (x, _) in values.items() if j != k)
        diff = 2 * m - peers[len(peers) // 2] - peers[(len(peers) - 1) // 2]
        flags = ""
        if m < 0:
            flags = "B" if y <= 0 else {-1: "BCD", 0: "BC", 1: "PBC"}[sign(diff)]
        selected[k] = [m, y, flags]
    return selected


def check(g, z, prior, prices, data):
    stats = defaultdict(list)
    groups = {**g["groups"], "combined": g["groups"]["joint"] + g["groups"]["market16"]}
    batches = defaultdict(list)
    for i, (w, tab) in enumerate(zip(g["windows"], prior["tables"], strict=True)):
        assert w["origin"] == tab["origin"]
        row = decisions(tab, w, data)
        assert row == z["dips"].get(w["origin"], {})
        t = ix(w["origin"])
        y = {
            k: (prod(prices[t + j][k] for j in range(1, 7)) - 10**18) / 10**16
            for k in w["cities"]
        }
        clean = not any(
            j // 12 in (2014, 2018, 2021) or ix("2023-05") <= j <= ix("2023-08")
            for j in range(t - 5, t + 6)
        )
        for group, ids in groups.items():
            block = [(m, sign(y[k]), a) for k, (m, _, a) in row.items() if k in ids]
            if block:
                batches[group, tab["kind"]].append(block)
            if group == "combined" or (group != "primary" and i < 19):
                continue
            for k in ids:
                f = w["cities"][k]["forecast_pct"]["A"]
                for a in "PBCD":
                    p = -f / 2 if k in row and a in row[k][2] else f
                    for tag, use in (
                        ("all", True),
                        ("recent", i >= 105),
                        ("outside", clean),
                    ):
                        if use:
                            stats[group, tag, a].append(
                                (sign(p) == sign(y[k]), bool(sign(p)), abs(p - y[k]))
                            )
    for group in groups:
        for kind in ("weekly", "monthly"):
            verify(batches[group, kind], z["selection"][group][kind])
    for (group, tag, a), rows in stats.items():
        section = z["audit" if tag == "outside" else "results"][group][tag]
        v = section["scores"][a]
        h, n, e = zip(*rows, strict=True)
        assert (len(rows), sum(h), sum(n)) == (
            section["n"],
            v["hits"],
            v["directional_n"],
        )
        assert abs(fsum(e) / len(rows) - v["mae_pp"]) < 1e-10


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_conditional_lottery():
    doc = load(LAST, SHA)
    assert doc["inputs"][VOLUME] == VOLUME_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read(VOLUME)["publication_proxy"]
    _, prices = tables(read)
    data = {
        "weekly": {
            r["id"]: r["rows"]
            for r in reports(doc, "PULSE")
            if r["status"] == "candidate"
        },
        "monthly": {
            r["month"]: r["rows"]
            for r in reports(doc, "MONTHLY")
            if r["status"] == "matched" and r["created"]
        },
    }
    for stage, z in doc["publication_proxy"].items():
        check(panel[stage], z, prior[stage], prices, data)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
