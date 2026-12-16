"""Independently verify primal and dual certificates, plus exact threshold sweeps."""

from collections import defaultdict
from math import prod

import pytest

from tests.analysis.test_city_resale_bearshrink_replay import LAST as PARENT
from tests.analysis.test_city_resale_bearshrink_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables

LAST = "city-resale-bearlimit-20261216-v1.json"
SHA = "905f795c6a01226e9c220dd614526315e3cda608d4a107878da0e86b6a89ed1a"


def reconstruct(g, prior, z, prices):
    result = []
    for w in g["windows"]:
        t = w["origin"]
        values = prior.get(t, {})
        for k, r in z.get(t, {}).items():
            group = "market16" if k in g["groups"]["market16"] else "joint"
            peers = [
                v["scores"]["P"] for j, v in values.items() if j in g["groups"][group]
            ]
            p = values[k]["scores"]["P"]
            rank = sum(1 if v < p else 0.5 if v == p else 0 for v in peers) / len(peers)
            a = w["cities"][k]["forecast_pct"]["A"]
            assert sign(a) == -1 and sign(-a / 2) == 1
            y = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            result.append(
                {
                    "origin": t,
                    "city": k,
                    "net": sign(y),
                    "R": rank,
                    "S": r["scores"]["P"],
                    "F": a,
                }
            )
    return sorted(result, key=lambda r: (r["origin"], r["city"]))


def check(rows, result):
    plus = sum(r["net"] == 1 for r in rows)
    assert (result["n"], result["errors"]) == (len(rows), plus)
    assert set(result["proofs"]) == {
        "S",
        "R",
        "F",
        "SR",
        "SF",
        "RF",
        "SRF",
        "city_S",
        "city_SRF",
    }
    for kind, proof in result["proofs"].items():
        local = kind.startswith("city_")
        keys = kind.removeprefix("city_")
        used = set()
        for i, j in proof["pairs"]:
            assert 0 <= i < len(rows) and 0 <= j < len(rows)
            assert i not in used and j not in used
            used.update([i, j])
            assert rows[i]["net"] == 1 and rows[j]["net"] == -1
            assert not local or rows[i]["city"] == rows[j]["city"]
            assert all(rows[i][k] <= rows[j][k] for k in keys)
        ceiling = plus - len(proof["pairs"])
        selected = set(proof["selected"])
        assert len(selected) == len(proof["selected"])
        assert all(0 <= i < len(rows) for i in selected)
        assert sum(rows[i]["net"] for i in selected) == ceiling == proof["max_net"]
        for i in selected:
            for j, r in enumerate(rows):
                if j in selected or (local and rows[i]["city"] != r["city"]):
                    continue
                assert any(r[k] < rows[i][k] for k in keys)
        if len(keys) == 1:
            pools = defaultdict(lambda: defaultdict(int))
            for r in rows:
                pools[r["city"] if local else "all"][r[keys]] += r["net"]
            total = 0
            for bins in pools.values():
                best = gain = 0
                for score in sorted(bins, reverse=True):
                    gain += bins[score]
                    best = max(best, gain)
                total += best
            assert total == ceiling


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_bearlimit_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    _, prices = tables(read)
    prior = read("city-resale-bearpair-20261216-v1.json")["publication_proxy"]
    shrink = read(PARENT)["publication_proxy"]
    for stage, g in read("city-resale-dissentrank-20261216-v1.json")[
        "publication_proxy"
    ].items():
        z = doc["publication_proxy"][stage]
        rows = reconstruct(g, prior[stage]["rows"], shrink[stage]["rows"], prices)
        assert rows == z["cases"]
        for k in ("primary", "other48", "market16"):
            cases = [r for r in rows if r["city"] in g["groups"][k]]
            estimates = z["bounds"][k]
            check(cases, estimates["all"])
            check(
                [r for r in cases if ix(r["origin"]) >= ix("2022-01")],
                estimates["late"],
            )
            check([r for r in cases if r["city"] != "北京"], estimates["outside"])
    assert (
        doc["oracle_only"]
        and not doc["passed"]
        and doc["verified_forecast_accuracy"] is None
    )
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
