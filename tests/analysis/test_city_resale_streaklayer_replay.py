"""Replay all layer pairs, overlapping dates and cyclic deletions without the runner."""

from collections import defaultdict

import pytest

from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_origin_replay import paths
from tests.analysis.test_city_resale_streakrelay_replay import LAST as PARENT
from tests.analysis.test_city_resale_streakrelay_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_streakrelay_replay import entry

LAST = "city-resale-streaklayer-20261216-v1.json"
SHA = "03176e1be71fc2eddfc718b3aa8b80d0dd2e58b6b1258d8ca3dba841e4e72add"


def check_sum(rows, summary):
    assert len(rows) == summary["n"]
    for k in ("net", "adverse", "delta"):
        assert sum(r[k] for r in rows) == pytest.approx(summary[k], abs=1e-8)


def check_blocks(rows, months, size, record):
    for length, result in record.items():
        n = len(months)
        w = int(length)
        nets, loss = [], []
        for start in range(n):
            kept = [r for r in rows if (months.index(r["origin"]) - start) % n >= w]
            nets.append(sum(r["net"] for r in kept))
            loss.append(sum(r["delta"] for r in kept) / ((n - w) * size))
        assert result["blocks"] == n
        assert min(nets) == result["min_net"]
        assert sum(x > 0 for x in nets) == result["positive"]
        assert max(loss) == pytest.approx(result["max_mae_change"], abs=1e-9)


def reconstruct(stage, g, path, old):
    moves = {}
    for w in g["windows"][20:]:
        t = w["origin"]
        for k in w["cities"]:
            a, b = [path[stage, ix(t) + v, k] for v in (-1, 0)]
            layers = "NUXZBLJ"
            sides = [
                "".join(j for i, j in enumerate(layers) if signs[i] * signs[-1] < 0)
                for signs in (a, b)
            ]
            flags = set()
            cross = []
            if a[-1] * b[-1] < 0:
                for i, j in enumerate(layers):
                    if a[i] == b[-1] and b[i] == a[-1]:
                        cross.append(j)
                        flags.add("D" if j == "J" else "P")
                if b[-1] in a[:6] and a[-1] in b[:6]:
                    flags.add("C")
            if "D" in old["rows"].get(t, {}).get(k, {}).get("actions", ""):
                flags.update("PBCD")
            if flags:
                moves.setdefault(t, {})[k] = {
                    "actions": "".join(j for j in "PBCD" if j in flags),
                    "month": w["reference_month"],
                    "opposition": sides,
                    "crossed": "".join(cross),
                }
    return moves


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_streaklayer():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    prior = load(PARENT, PARENT_SHA)
    panel, dates, prices = context(doc)
    path = paths(lambda k: load(k, doc["inputs"][k]), panel)
    months = {ix(t) for z in prior["publication_proxy"].values() for t in z["rows"]}
    blocked = set(prior["excluded"][1])
    full = blocked.union(
        w["origin"]
        for w in panel["initial"]["windows"]
        if any(abs(ix(w["origin"]) - v) < 6 for v in months)
    )
    assert doc["excluded"] == [sorted(blocked), sorted(full)]
    pairs = defaultdict(dict)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        old = prior["publication_proxy"][stage]
        z = doc["publication_proxy"][stage]
        moves = reconstruct(stage, g, path, old)
        assert moves == z["rows"]
        verify_stats(z, g, labels, moves)
        for group, r in z["signal"].items():
            seq = g["windows"][0 if group == "primary" else 19 :]
            keys = g["groups"][group]
            layers = defaultdict(list)
            history = defaultdict(list)
            for w in seq:
                t = w["origin"]
                for k, v in moves.get(t, {}).items():
                    if k not in keys:
                        continue
                    assert "B" in v["actions"], "revisit new non-relay moves"
                    row = entry(
                        w, k, w["cities"][k]["forecast_pct"]["A"], prices, labels
                    )
                    for j in v["crossed"]:
                        layers[j].append(row)
                    for ref in ("A", "alarm"):
                        if ref == "alarm" and "B" in old["rows"][t][k]["actions"]:
                            continue
                        history[ref].append(row)
                        pairs[group, ref].setdefault((k, w["reference_month"]), {})[
                            w["issued_on"]
                        ] = row
            for j, s in r["layer"].items():
                check_sum(layers[j], s)
            for a, x in r["added"].items():
                assert doc["first"][group][a]["n"] == 0
                check_sum([], x)
                for q in x["purged"]:
                    check_sum([], q)
            for ref, item in r["stability"].items():
                check_blocks(history[ref], [w["origin"] for w in seq], len(keys), item)
    for (group, ref), cases in pairs.items():
        check_sum([v[min(v)] for v in cases.values()], doc["parent_first"][group][ref])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
