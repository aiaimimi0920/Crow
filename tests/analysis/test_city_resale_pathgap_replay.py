"""Independently scan back for each opponent, then recompute all gains."""

from collections import defaultdict
from fractions import Fraction
from math import prod

import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathlocal_replay import LAST as LOCAL
from tests.analysis.test_city_resale_pathswap_replay import LAST as PARENT
from tests.analysis.test_city_resale_pathswap_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-pathgap-20261216-v1.json"
SHA = "c5192fb1b9734a4f5a0a462e86d22c024e972472d5bd459732874896d1f8f53b"


def scan(t, k, peers, calls, signs, old):
    m = abs(calls[t][k])
    h = signs[t][k][0]
    support = []
    total = 0
    votes = [0] * 4
    for j in sorted(peers):
        if j == k or signs[t][j][0] != h:
            continue
        for q in old:
            if k not in signs[q] or j not in signs[q]:
                continue
            a, y = signs[q][k]
            b, z = signs[q][j]
            if a == b == h and y * z == -1:
                break
        else:
            continue
        total += 1
        u, v, n = abs(calls[q][k]), abs(calls[q][j]), abs(calls[t][j])
        tests = (
            m < v < u < n and h == y,
            m < n and u > v and h == y,
            m < n and h == y,
            m < n and h != y,
        )
        if tests[0]:
            support.append([j, q])
        for i, value in enumerate(tests):
            votes[i] += value
    if total:
        flags = "".join(
            a for a, count in zip("PBCD", votes, strict=True) if count > total // 2
        )
        return {"actions": flags, "n": total, "votes": votes, "support": support}


def verify_control(moves, group, ref, signs, h):
    months = defaultdict(list)
    votes = []
    selected = []
    switched = 0
    for t, batch in moves.items():
        for k, r in batch.items():
            a, y = signs[t][k]
            if k not in group or a != h:
                continue
            chosen = "P" in r["actions"]
            months[t].append((-h * y, chosen))
            if chosen:
                selected.append(-h * y)
                votes.extend(q for _, q in r["support"])
                switched += sum(
                    y == -h and signs[t][j][1] == h for j, _ in r["support"]
                )
    expected = sum(
        Fraction(sum(v for v, _ in b), len(b)) * sum(m for _, m in b)
        for b in months.values()
    )
    assert abs(ref["expected"] - float(expected)) < 1e-10
    assert ref["comparable"] == sum(map(len, months.values()))
    assert ref["errors"] == sum(v == 1 for b in months.values() for v, _ in b)
    assert (ref["n"], ref["saved"], ref["net"]) == (
        len(selected),
        selected.count(1),
        sum(selected),
    )
    assert (ref["votes"], ref["months"], ref["swaps"]) == (
        len(votes),
        sorted(set(votes)),
        switched,
    )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_gap_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    scored = read(LOCAL)["publication_proxy"]
    dates, prices = tables(read)
    for stage, g in panel.items():
        z = doc["publication_proxy"][stage]
        calls = {}
        labels = {}
        signs = {}
        ready = {}
        moves = {}
        for w, r in zip(g["windows"], scored[stage]["forecasts"], strict=True):
            t = w["origin"]
            assert r["origin"] == t
            m = ix(t) - (2 if stage == "initial" else 1)
            assert m == ix(w["reference_month"])
            assert w["issued_on"] == (t if stage == "initial" else dates[m])
            old = sorted(
                (q for q, d in ready.items() if d < w["issued_on"] and ix(q) + 6 < m),
                reverse=True,
            )
            months = range(ix(t) + 1, ix(t) + 7)
            ready[t] = max(dates[i] for i in months)
            for k in w["cities"]:
                labels[t, k] = (prod(prices[i][k] for i in months) - 10**18) / 10**16
            calls[t] = {k: w["cities"][k]["forecast_pct"]["A"] for k in r["rows"]}
            signs[t] = {k: (sign(f), sign(labels[t, k])) for k, f in calls[t].items()}
            for name in ("joint", "market16"):
                peers = calls[t].keys() & set(g["groups"][name])
                for k in peers:
                    if row := scan(t, k, peers, calls, signs, old):
                        moves.setdefault(t, {})[k] = row
        assert moves == z["ballots"]
        verify_stats(z, g, labels, moves)
        for group, ids in g["groups"].items():
            for side, h in (("up", 1), ("down", -1)):
                verify_control(moves, ids, z["control"][group][side], signs, h)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
