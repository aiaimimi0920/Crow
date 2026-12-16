"""Rebuild local events by city and enumerate the same-month alternatives."""

from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date, timedelta
from itertools import combinations

import pytest

from tests.analysis.test_city_resale_bjfunding_source import sources as old
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_fundtext_source import sources
from tests.analysis.test_city_resale_fundwait_replay import LAST as PARENT
from tests.analysis.test_city_resale_fundwait_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)

LAST = "city-resale-fundmap-20261216-v1.json"
SHA = "0f8472deee4147b6e5e6dd4f3444eaf734755c58e3f1d9ef084cf59cb2fd21f1"
ARTICLES = {
    "深圳": [-9399046, -9554321, 9658978, 9684003],
    "广州": [-9399046, -9554321, 9657110, 9975768],
    "西安": [-9399224],
    "合肥": [-9399224, 9657110],
    "杭州": [-9399224, 9657110],
    "武汉": [9657110],
    "厦门": [9657110],
    "南京": [9657110],
    "成都": [9657110],
}


def schedule(g, lag):
    records = {**old(), **sources()}
    dates = [w["issued_on"] for w in g["windows"]]
    origins = {ix(w["origin"]): i for i, w in enumerate(g["windows"])}
    now = defaultdict(list)
    waits = defaultdict(list)
    for k, entries in ARTICLES.items():
        for n in entries:
            key = str(abs(n))
            r = records[key]
            assert r["retrieved"][:10] > dates[-1]
            day = str(date.fromisoformat(r["published"]) + timedelta(days=lag))
            now[bisect_right(dates, day), k].append((key, 1 if n > 0 else -1))
            waits[origins[ix(day) + 2], k].append((key, 1 if n > 0 else -1))
    return now, waits


def allocations(ws, labels, cities, moves):
    ways = Counter({0: 1})
    for w in ws:
        t = w["origin"]
        if t not in moves:
            continue
        for h in (1, -1):
            enabled = [
                k
                for k in cities
                if k != "北京" and h * w["cities"][k]["forecast_pct"]["A"] > 0
            ]
            n = sum("P" in moves[t].get(k, {}).get("actions", "") for k in enabled)
            if n:
                gains = [
                    int(h * labels[t, k] < 0) - int(h * labels[t, k] > 0)
                    for k in enabled
                ]
                result = Counter()
                for subset in combinations(gains, n):
                    for x, count in ways.items():
                        result[x + sum(subset)] += count
                ways = result
    return {str(k): v for k, v in ways.items()}


def verify(g, labels, z, lag):
    now, waits = schedule(g, lag)
    moves = {}
    for i, k in sorted(now.keys() | waits.keys()):
        w = g["windows"][i]
        t = w["origin"]
        r = z["press"][t][k]
        immediate = now.get((i, k), [])
        delayed = waits.get((i, k), [])
        assert r["ids"] == [a for a, _ in immediate]
        assert (r["wait"] or {}).get("ids", []) == [a for a, _ in delayed]
        # No direction conflict in the mapped local releases.
        following = waits.get((i + 1, k), []) + [
            p for p in waits.get((i + 2, k), []) if p in immediate
        ]
        if delayed:
            assert len({s for _, s in delayed + following}) == 1
            assert r["wait"]["vote"] == delayed[0][1]
            assert r["wait"]["later"] == [a for a, _ in following]
        f = w["cities"][k]["forecast_pct"]["A"]
        a = ""
        if immediate and immediate[0][1] * f < 0:
            a = "PC" if f < 0 else "PB"
        if delayed and delayed[0][1] * f < 0:
            a += "D"
        if a:
            moves.setdefault(t, {})[k] = {"actions": a}
    assert z["rows"] == moves
    assert sum(len(v) for v in z["press"].values()) == len(now.keys() | waits.keys())
    verify_stats(z, g, labels, moves)
    for key in ("primary", "other48", "market16"):
        assert z["matched"][key] == allocations(
            g["windows"], labels, g["groups"][key], moves
        )
    if not lag:
        verify_loss(z, g, labels, moves)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_map():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        verify(g, labels, z, 0)
        verify(g, labels, z["delay"], 7)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
