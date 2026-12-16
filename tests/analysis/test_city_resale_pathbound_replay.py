"""Verify optimality witnesses without constructing a matching or fitting a model."""

from math import prod

import numpy as np
import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathflow_replay import LAST as FLOW
from tests.analysis.test_city_resale_pathflow_replay import SHA as FLOW_SHA
from tests.analysis.test_city_resale_pathnews_replay import LAST as NEWS
from tests.analysis.test_city_resale_pathnews_replay import SHA as NEWS_SHA

LAST = "city-resale-pathbound-20261216-v1.json"
SHA = "a504f3e58bee5314847f3377c6a90b3376672500f6095843e34a37382930445c"


def verify(rows, summary):
    gains = np.array([r[2] for r in rows])
    assert summary["n"] == len(rows) and summary["errors"] == sum(gains == 1)
    assert set(summary["proofs"]) == {
        "B",
        "F",
        "N",
        "BF",
        "BN",
        "FN",
        "BFN",
        "side",
        "local",
    }
    for arm, proof in summary["proofs"].items():
        fields = arm if arm.isupper() else "BFN"
        scores = np.array([[r[3 + "BFN".index(a)] for a in fields] for r in rows])
        block = {"side": 1, "local": 2}.get(arm, 0)
        partitions = [r[:block] for r in rows]
        selected = proof["selected"]
        assert len(set(selected)) == len(selected)
        assert all(0 <= i < len(rows) for i in selected)
        assert sum(gains[i] for i in selected) == proof["max_net"]
        # A feasible correction may not omit even a neutral dominating row.
        skipped = np.ones(len(rows), dtype=bool)
        skipped[selected] = False
        for i in selected:
            mask = skipped.copy()
            for vec, q in zip(scores.T, scores[i], strict=True):
                mask &= vec >= q
            assert all(partitions[j] != partitions[i] for j in np.flatnonzero(mask))
        used = set()
        for i, j in proof["pairs"]:
            assert 0 <= i < len(rows) and 0 <= j < len(rows)
            assert (gains[i], gains[j]) == (1, -1)
            assert i not in used and j not in used
            assert partitions[i] == partitions[j] and (scores[i] <= scores[j]).all()
            used.update([i, j])
        assert summary["errors"] - len(proof["pairs"]) == proof["max_net"]


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_certificate_from_original_ticks():
    doc = load(LAST, SHA)
    assert doc["oracle_only"] and not doc["passed"]
    assert doc["verified_forecast_accuracy"] is None
    assert doc["inputs"][NEWS] == NEWS_SHA and doc["inputs"][FLOW] == FLOW_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    panel, flow, news = [
        read(f)["publication_proxy"]
        for f in ("city-resale-dissentrank-20261216-v1.json", FLOW, NEWS)
    ]
    _, prices = tables(read)
    for stage, g in panel.items():
        for name in ("primary", "external", "other48", "market16"):
            batch = {"all": [], "recent": [], "strict": []}
            for i, w in enumerate(g["windows"]):
                t = ix(w["origin"])
                outside = not any(
                    j // 12 in (2014, 2018, 2021) or ix("2023-05") <= j <= ix("2023-08")
                    for j in range(t - 5, t + 6)
                )
                for k in g["groups"][name]:
                    f = flow[stage]["forecasts"][i]["rows"].get(k)
                    n = news[stage]["forecasts"][i]["rows"].get(k)
                    if not f:
                        assert not n
                        continue
                    assert f[3] == n[3]
                    h = sign(w["cities"][k]["forecast_pct"]["A"])
                    y = (prod(prices[t + j][k] for j in range(1, 7)) - 10**18) / 10**16
                    row = (h, k, -h * sign(y), f[3], f[5], n[5])
                    batch["all"].append(row)
                    if i >= 105:
                        batch["recent"].append(row)
                    if outside and not ix("2018-08") <= t <= ix("2021-05"):
                        batch["strict"].append(row)
            for tag, rows in batch.items():
                verify(rows, doc["publication_proxy"][stage]["bounds"][name][tag])
