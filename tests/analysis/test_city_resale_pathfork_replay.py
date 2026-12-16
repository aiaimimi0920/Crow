"""Rebuild eligible opponents from individual calls and derive exclusions from outcomes."""

from collections import Counter, defaultdict
from math import prod

import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign
from tests.analysis.test_city_resale_pathpeer_replay import LAST as PARENT
from tests.analysis.test_city_resale_pathpeer_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_pathshock_replay import LAST as SHOCK
from tests.analysis.test_city_resale_pathshock_replay import inputs
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-pathfork-20261216-v1.json"
SHA = "6ab95e8b19abeceb2c8b5b12a1764385dfec762d30b956b982927a3ec6dd0a7f"


def rebuild(g, rows, prices, new):
    moves = {}
    edges = defaultdict(list)
    labels = {}
    discoveries = set()
    for w in g["windows"]:
        t = w["origin"]
        m = ix(w["reference_month"])
        for k in w["cities"]:
            labels[t, k] = (
                prod(prices[ix(t) + j][k] for j in range(1, 7)) - 10**18
            ) / 10**16
        refs = rows.get(t, {})
        for key in ("primary", "other48", "market16"):
            keys = set(g["groups"][key]) & refs.keys()
            calls = {k: w["cities"][k]["forecast_pct"]["A"] for k in keys}

            def values(k, m=m, refs=refs):
                raw = new[m][k]
                return (
                    round(raw - refs[k]["now"]["e"], 10),
                    raw,
                    prices[m][k] - 1000,
                    new[m - 1][k],
                )

            val = {k: values(k) for k in keys}
            for k, a in calls.items():
                peers = sorted(
                    j
                    for j, b in calls.items()
                    if j != k and a * b > 0 and abs(a - b) < 0.10000000001
                )
                if not peers:
                    continue
                actions = ""
                h = sign(a)
                for col, arm in enumerate("PBCD"):
                    contrary = sum(val[j][col] * h <= 0 for j in peers)
                    if val[k][col] * h < 0 and contrary * 2 < len(peers):
                        actions += arm
                moves.setdefault(t, {})[k] = {"actions": actions, "peers": peers}
                for j in peers:
                    if k < j:
                        net = [-h * sign(labels[t, x]) for x in (k, j)]
                        if key == "primary" and net[0] * net[1] == -1:
                            discoveries.add((t, m))
                        edges[key].append(
                            (
                                t,
                                m,
                                k,
                                j,
                                net,
                                [
                                    h * (x - y)
                                    for x, y in zip(val[k], val[j], strict=True)
                                ],
                            )
                        )
    return labels, moves, edges, discoveries


def audit(z, edges, discoveries):
    tables = {m for _, m in discoveries}
    origins = {ix(t) for t, _ in discoveries}
    repeated = {}
    for key, pairs in edges.items():
        stats = z["signal"][key]
        members = {(t, k) for t, m, i, j, net, diff in pairs for k in (i, j)}
        counts = Counter(
            "flat"
            if 0 in nets
            else "split"
            if sum(nets) == 0
            else "both_wrong"
            if sum(nets) > 0
            else "both_right"
            for _, _, _, _, nets, _ in pairs
        )
        counts["matched"] = len(members)
        assert counts == Counter(stats["counts"])
        for j, a in enumerate("PBCD"):
            ref = Counter(stats["arms"][a])
            totals = Counter()
            for _, _, _, _, nets, diff in pairs:
                mixed = nets[0] * nets[1] < 0
                if diff[j] == 0:
                    totals["tied"] += mixed
                else:
                    n = nets[int(diff[j] > 0)]
                    totals["picked"] += 1
                    totals["net"] += n
                    totals["won"] += int(mixed and n > 0)
            used = set()
            for r in z["audit"][key]["ledger"]:
                if a not in r["actions"]:
                    continue
                t, k = r["origin"], r["city"]
                assert (t, k) in members
                m = next(m for q, m, *_ in pairs if q == t)
                used.add((m, k))
                totals["no_beijing"] += r["net"] * (k != "北京")
                for tag, ok in (
                    ("new_table", m not in tables),
                    ("disjoint", all(abs(ix(t) - v) >= 6 for v in origins)),
                ):
                    if ok:
                        totals[tag + "_n"] += 1
                        totals[tag + "_net"] += r["net"]
            assert totals == ref
            repeated[key, a] = used
    return repeated


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_fork_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    _, prices, new = inputs(read)
    prior = read(SHOCK)["publication_proxy"]
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    discoveries = set()
    edges = {}
    for s, g in panel.items():
        z = doc["publication_proxy"][s]
        labels, moves, edges[s], found = rebuild(g, prior[s]["rows"], prices, new)
        assert z["rows"] == moves
        verify_stats(z, g, labels, moves)
        discoveries.update(found)
    assert len({m for t, m in discoveries}) == 6
    first, second = [
        audit(doc["publication_proxy"][s], edges[s], discoveries)
        for s in ("initial", "revision")
    ]
    for key, vals in doc["overlap"].items():
        for arm, n in vals.items():
            assert n == len(first[key, arm] & second[key, arm])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
