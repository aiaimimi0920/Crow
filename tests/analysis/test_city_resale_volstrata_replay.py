"""Rebuild strata by adding one item at a time, independently of binomial formula."""

from collections import Counter, defaultdict
from math import fsum

import pytest

from tests.analysis.test_city_resale_gtv_replay import ROOT, load
from tests.analysis.test_city_resale_landentry_replay import check_stats
from tests.analysis.test_city_resale_volpresence_replay import LAST as PARENT
from tests.analysis.test_city_resale_volpresence_replay import SHA as PARENT_SHA

LAST = "city-resale-volstrata-20261216-v1.json"
SHA = "815c05a32e06a55c6e5593422b819577c77b912e37a4144cb413fe6cc63a97dd"


def verify_distribution(rows, key, report):
    groups = defaultdict(list)
    for r in rows:
        groups[r["group"], tuple(r[k] for k in key.split("_"))].append(r)
    hist = Counter({0: 1})
    n = net = free = movable = change = 0
    for v in groups.values():
        hits = [r["net"] for r in v if "P" in r["actions"]]
        m = len(hits)
        n += m
        net += sum(hits)
        if 0 < m < len(v):
            free += 1
            movable += m
            change += sum(hits)
        draws = [hist] + [Counter() for _ in range(m)]
        for r in v:
            for j in range(m, 0, -1):
                for val, count in draws[j - 1].items():
                    draws[j][val + r["net"]] += count
        hist = draws[m]
    assert report["distribution"] == [list(x) for x in sorted(hist.items())]
    assert (report["free"], report["movable"], report["free_net"]) == (
        free,
        movable,
        change,
    )
    assert (report["n"], report["net"], report["count"]) == (n, net, sum(hist.values()))
    assert report["at_least"] == sum(c for a, c in hist.items() if a >= net)
    assert report["expected"] == pytest.approx(
        sum(a * c for a, c in hist.items()) / sum(hist.values())
    )


def verify(rows, v):
    for k, q in v["matched"].items():
        verify_distribution(rows, k, q)
    for k, q in v["removed"].items():
        part = [r for r in rows if "P" in r["actions"]]
        if k != "year":
            part = [r for r in part if r["city"] not in ("北京", "成都", "南昌")]
        if k != "cities":
            part = [r for r in part if r["origin"][:4] != "2019"]
        if k == "early":
            part = [r for r in part if r["origin"][:7] < "2025-12"]
        assert q["n"] == len(part)
        for f in ("net", "adverse", "delta"):
            assert q[f] == pytest.approx(fsum(r[f] for r in part))
    for a, q in v["audit"].items():
        selected = sorted(
            [r for r in rows if a in r["actions"]], key=lambda r: r["origin"]
        )
        check_stats(selected, q)
        if "all" not in v:
            continue
        for tag in ("all", "recent"):
            part = [r for r in selected if tag == "all" or r["origin"][:7] >= "2020-07"]
            s = v[tag]["scores"]
            assert s[a]["hits"] - s["R"]["hits"] == sum(r["net"] for r in part)
            assert s[a]["coverage"] == s["R"]["coverage"]
            assert s[a]["mae"] - s["R"]["mae"] == pytest.approx(
                fsum(r["delta"] for r in part) / v[tag]["n"], abs=1e-9
            )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_volstrata():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    source = load(PARENT, PARENT_SHA)
    protocol = (
        ROOT.parents[1]
        / "docs/analysis/six-month/CITY_RESALE_VOLSTRATA_PROTOCOL_20261216.md"
    ).read_text(encoding="utf8")
    centers = set(
        protocol.split("固定中心组为")[1].split("（仅研究面板内）")[0].split("、")
    )
    assert len(centers) == 34
    for stage, z in doc["publication_proxy"].items():
        pooled = []
        for key in ("primary", "other48", "market16"):
            ref = source["publication_proxy"][stage][key]
            expected = []
            for r in ref["ledger"]:
                core = r["city"] in centers
                a = "P" if "P" in r["actions"] else ""
                if core:
                    a += "B" if r["last"] else "BC"
                elif a:
                    a += "D"
                expected.append(
                    dict(r, actions=a, group=key, center=core, year=r["origin"][:4])
                )
            assert expected == z[key]["ledger"]
            for tag in ("all", "recent"):
                for a in "JARP":
                    assert z[key][tag]["scores"][a] == ref[tag]["scores"][a]
            verify(expected, z[key])
            pooled.extend(expected)
        verify(pooled, z["pooled"])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
