"""Independent bullish pool, rank reconstruction, anchors and block resampling."""

from itertools import combinations
from math import prod

import numpy as np
import pytest

from tests.analysis.test_city_resale_bankedge_replay import LAST as PARENT
from tests.analysis.test_city_resale_bankedge_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_bankedge_replay import compare
from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-bankfade-20261216-v1.json"
SHA = "1cbdf81faaae3e0fdafca1560f7e7e91d175fa9418f3d21af2c4f38bb33c69f2"


def build(q, city):
    prices = {
        k: city[k]["forecast_pct"]["A"] for k in q["stable"] if q["stable"][k] == 1
    }
    comps = {k: {} for k in prices}
    for l, r in combinations(prices, 2):
        v = q["quotes"]["votes"]
        a, b = [sign(v[l][j][1] - v[r][j][1]) for j in (0, 1)]
        if a * b:
            for k, j, d in ((l, r, 1), (r, l, -1)):
                rank = "".join("L" if h != d else "H" for h in (a, b))
                comps[k][j] = [rank, prices[k] < prices[j]]
    moves = {}
    for k, opps in comps.items():
        n = len(opps)
        if not n:
            continue
        totals = [0] * 4
        for rank, small in opps.values():
            for i, yes in enumerate(
                (small and rank == "LH", rank == "LH", small, small and rank == "HL")
            ):
                totals[i] += int(yes)
        moves[k] = {
            "actions": "".join(a for i, a in enumerate("PBCD") if totals[i] > n // 2),
            "counts": totals,
            "n": n,
        }
    return comps, moves


def difference(peers, values, tag, skip):
    layer, arm = tag.split("_")
    out = []
    for j in peers.keys() - skip:

        def avg(rank, j=j):
            group = [
                values[k]
                for k in peers.keys() - skip
                if peers[k].get(j) == [rank, layer == "weak"]
            ]
            return np.mean(group, axis=0) if group else None

        a, b = avg("LH"), avg(arm)
        if a is not None and b is not None:
            out.append(a - b)
    return out


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_bullish():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read(PARENT)["publication_proxy"]
    for stage, g in panel.items():
        z = doc["publication_proxy"][stage]
        moves = {}
        labels = {}
        by = {
            (a, b): {}
            for a in ("weak_LL", "weak_HH", "rest_LL", "rest_HH")
            for b in ("all", "others", "excluded")
        }
        for w in g["windows"]:
            t = w["origin"]
            comps, flags = build(prior[stage]["intervals"][t], w["cities"])
            assert comps == z["match"][t]
            if flags:
                moves[t] = flags
            values = {}
            for k, c in w["cities"].items():
                y = labels[t, k] = (
                    prod(prices[ix(t) + d][k] for d in range(1, 7)) - 10**18
                ) / 10**16
                f = c["forecast_pct"]["A"]
                err = abs(f - y)
                values[k] = np.array(
                    [int(y < 0), y, err, -sign(y), abs(y + f * 0.5) - err, f]
                )
            for (tag, group), months in by.items():
                months[t] = (
                    []
                    if group == "excluded" and t[:4] in ("2017", "2018")
                    else difference(
                        comps, values, tag, {"北京"} if group == "others" else set()
                    )
                )
        assert moves == z["rows"]
        verify_stats(z, g, labels, moves)
        for (tag, group), months in by.items():
            ref = z["mechanism"][tag][group]
            compare(months, ref)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
