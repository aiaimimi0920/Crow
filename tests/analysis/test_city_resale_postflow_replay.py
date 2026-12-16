"""Replay both clocks with independent comparisons of exact interval endpoints."""

from datetime import date, timedelta
from fractions import Fraction
from itertools import product
from math import prod
from statistics import mean

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_juryprice_replay import LAST as PARENT
from tests.analysis.test_city_resale_juryprice_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_postflow_source import LAST, SHA, reports


def bounds(amounts, h):
    return [Fraction(-h * x, y) for x in amounts[:2] for y in amounts[2:]]


def duel(a, b, h):
    votes = []
    for x, y in zip(a, b, strict=True):
        u, v = bounds(x, h), bounds(y, h)
        votes.append(int(min(u) > max(v)) - int(max(u) < min(v)))
    return [*votes, votes[0] if votes[0] == votes[1] else 0]


def choose(tables, w, days):
    visible = {
        ix(m): (m, r)
        for m, r in tables.items()
        if date.fromisoformat(r["ready"]) + timedelta(days=days)
        < date.fromisoformat(w["issued_on"])
    }
    ends = [i for i in visible if 1 <= ix(w["origin"]) - i <= 2]
    if not ends:
        return None, None, {}
    end = max(ends)
    m, b = visible[end]
    if end - 1 not in visible:
        return m, None, {}
    prev, a = visible[end - 1]
    if m[:4] != prev[:4] or set(a["units"]) != set(b["units"]) or not b["units"]:
        return m, None, {}
    kind = "handled" if m >= "2025-07" else "sent"
    values = {}
    for k in a["cities"].keys() & b["cities"].keys():
        if len(a["cities"][k]) == len(b["cities"][k]) == 2:
            arr = [b["cities"][k][j] + a["cities"][k][j] for j in (kind, "revenue")]
            if all(x[0] > x[3] for x in arr):
                values[k] = arr
    return m, kind, values


def decisions(g, tables, dates, prices, lag):
    moves = {}
    for w in g["windows"]:
        t = w["origin"]
        m, kind, rates = choose(tables, w, lag)
        if not m:
            continue
        end = max(i for i, d in dates.items() if d <= w["issued_on"])
        calls = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
        eligible = {k for k in calls if calls[k] * (prices[end][k] - 1000) > 0}
        for k in eligible:
            r = moves.setdefault(t, {})[k] = {"month": m, "kind": kind, "actions": ""}
            if k not in rates:
                continue
            h = 1 if calls[k] > 0 else -1
            peers = [
                j for j in eligible.intersection(rates) if j != k and calls[j] * h > 0
            ]
            r.update(ratios=rates[k], peers=len(peers))
            if len(peers) < 3:
                continue
            v = [duel(rates[k], rates[j], h) for j in peers]
            if all(min(q) == 1 for q in v):
                r["actions"] += "P"
            if all(q[0] == 1 for q in v):
                r["actions"] += "B"
            if all(q[1] == 1 for q in v):
                r["actions"] += "C"
            if sum(min(q) == 1 for q in v) > len(peers) // 2:
                r["actions"] += "D"
    return moves


def matched(g, z, prices, labels, moves):
    for key in ("all", "strict"):
        groups = []
        for w in g["windows"]:
            t = w["origin"]
            for h in (-1, 1):
                bad, good = [], []
                for k, r in moves.get(t, {}).items():
                    f = w["cities"][k]["forecast_pct"]["A"]
                    if "ratios" not in r or f * h <= 0:
                        continue
                    y = labels[t, k] * h
                    if key == "strict":
                        ends = [
                            prod(2 * prices[ix(t) + i][k] + e for i in range(1, 7))
                            - 2000**6
                            for e in (-1, 1)
                        ]
                        if ends[0] * ends[1] <= 0:
                            continue
                    if y:
                        (bad if y < 0 else good).append(
                            (r["ratios"], abs(f), r["month"])
                        )
                votes = []
                for (u, x, m), (v, y, _) in product(bad, good):
                    votes.append(duel(u, v, h) + [int(x < y) - int(x > y)])
                if votes:
                    groups.append(
                        {
                            "origin": t,
                            "month": bad[0][2],
                            "h": h,
                            "n": len(votes),
                            "scores": [
                                [col.count(j) for j in (1, -1, 0)]
                                for col in zip(*votes, strict=True)
                            ],
                        }
                    )
        ref = z["pairs"][key]
        assert ref["groups"] == groups
        for i, s in enumerate(ref["rank"]):
            vals = [r["scores"][i] for r in groups]
            assert s["counts"] == [sum(v[j] for v in vals) for j in range(3)]
            diffs = [Fraction(a - b, a + b + c) for a, b, c in vals]
            assert s["edge"] == (pytest.approx(float(mean(diffs))) if diffs else None)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_postflow():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    tables = reports()["months"]
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        for lag, target in [(0, z), (7, z["delayed"])]:
            moves = decisions(g, tables, dates, prices, lag)
            assert moves == target["rows"]
            verify_stats(target, g, labels, moves)
            matched(g, target, prices, labels, moves)
            if not lag:
                verify_loss(target, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
