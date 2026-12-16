"""Verify income ratios by enumerating the four city revenue intervals."""

from datetime import date, timedelta
from fractions import Fraction
from itertools import product

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_postflow_replay import matched
from tests.analysis.test_city_resale_postflow_source import LAST as PARENT
from tests.analysis.test_city_resale_postflow_source import SHA as PARENT_SHA
from tests.analysis.test_city_resale_postflow_source import reports

LAST = "city-resale-postyear-20261216-v1.json"
SHA = "30b470fbc7b9f3278b972299c3f1207b5aef96b566659cb2b36219863699f143"


def range_box(values):
    temp = [(a * d, b * c) for a, b, c, d in product(*values)]
    return [
        min(x for x, _ in temp),
        max(x for x, _ in temp),
        min(y for _, y in temp),
        max(y for _, y in temp),
    ]


def intervals(values, h):
    corners = [
        [-h * Fraction(a, c), -h * Fraction(a, b) / Fraction(c, d), -h * Fraction(a, b)]
        for a, b, c, d in product(*values)
    ]
    return [(min(v), max(v)) for v in zip(*corners, strict=True)]


def actions(candidates, k, h):
    rest = [p for j, p in candidates.items() if j != k]
    if len(rest) < 3:
        return ""
    mine, f = candidates[k]
    level, pace = (mine[i][0] > -h for i in [0, 1])
    strong = (
        level
        and pace
        and sum(
            other[0][1] < mine[0][0] and other[1][1] < mine[1][0] for other, _ in rest
        )
        > len(rest) // 2
    )
    vote = ""
    if strong:
        vote = "PB" if sum(x > f for _, x in rest) > len(rest) // 2 else "B"
    if pace and mine[1][0] > max(v[1][1] for v, _ in rest):
        vote += "C"
    if mine[2][0] > max(v[2][1] for v, _ in rest):
        vote += "D"
    return vote


def rebuild(g, old, tables, delay):
    days = {w["origin"]: date.fromisoformat(w["issued_on"]) for w in g["windows"]}
    values = {
        w["origin"]: {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
        for w in g["windows"]
    }
    moves = {}
    for t, rows in old["rows"].items():
        visible = {
            ix(m): r
            for m, r in tables.items()
            if date.fromisoformat(r["ready"]) + timedelta(days=delay) < days[t]
        }
        end = max(i for i in visible if ix(t) - i in (1, 2))
        m = next(iter(rows.values()))["month"]
        assert ix(m) == end
        indices = [end - j for j in (0, 1, 12, 13)]
        available = not m.endswith("-01") and all(
            i in visible and visible[i]["cities"] for i in indices
        )
        kind = ("handled" if m >= "2025-07" else "sent") if available else None
        group = moves[t] = {}
        for h in (1, -1):
            candidates = {}
            for k in rows:
                if h * values[t][k] <= 0:
                    continue
                r = group[k] = {"month": m, "kind": kind, "actions": ""}
                if not available:
                    continue
                seq = [visible[i]["cities"].get(k, {}).get("revenue") for i in indices]
                if not all(seq):
                    continue
                a, b, c, d = seq
                if min(a) <= max(b) or min(c) <= max(d):
                    continue
                size = abs(values[t][k])
                r.update(ratios=[a + c, range_box(seq)], plain=a + b, magnitude=size)
                candidates[k] = (intervals(seq, h), size)
            for k in candidates:
                group[k]["actions"] = actions(candidates, k, h)
    return moves


def compare(z, old):
    for tag, v in z["signal"].items():

        def ids(q, tag=tag):
            return {
                (r["origin"], r["city"])
                for r in q["audit"][tag]["ledger"]
                if "ratios" in r
            }

        a, b = ids(old), ids(z)
        ledger = z["audit"][tag]["ledger"]
        for name, keys in (("shared", a & b), ("added", b - a), ("lost", a - b)):
            assert v["coverage"][name] == [
                len(keys),
                sum(r["net"] == 1 for r in ledger if (r["origin"], r["city"]) in keys),
            ]
        for label in ("city", "year", "both"):
            chosen = [
                r
                for r in ledger
                if "P" in r["actions"]
                and not ("杭州" == r["city"] and label != "year")
                and not (r["month"][:4] == "2024" and label != "city")
            ]
            assert v["exclude"][label]["net"] == sum(r["net"] for r in chosen)
            assert v["exclude"][label]["delta"] == pytest.approx(
                sum(r["delta"] for r in chosen)
            )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_postyear():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    tables = reports()["months"]
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        prior = load(PARENT, PARENT_SHA)["publication_proxy"][stage]
        for lag, target, old in [(0, z, prior), (7, z["delayed"], prior["delayed"])]:
            moves = rebuild(g, old, tables, lag)
            assert moves == target["rows"]
            verify_stats(target, g, labels, moves)
            compare(target, old)
            matched(g, target, prices, labels, moves)
            if not lag:
                verify_loss(target, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
