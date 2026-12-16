"""Recompute prior-issue and within-origin switches directly from signed forecasts."""

from collections import defaultdict
from math import prod

import pytest

from tests.analysis.test_city_resale_alarmexit_replay import decisions, recreate
from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
    verify_stats,
)
from tests.analysis.test_city_resale_streakcross_replay import LAST as PARENT
from tests.analysis.test_city_resale_streakcross_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_streaklease_replay import check_extras, controls

LAST = "city-resale-streakrelay-20261216-v1.json"
SHA = "0bca624616eb056dc0e3b15e4857d210f12ecabb926f95a5d3e694f4a3628338"


def exclusions(parent, panel):
    targets, prints = set(), set()
    for z in parent["publication_proxy"].values():
        for t, rows in z["rows"].items():
            for k, row in rows.items():
                if "P" in row["actions"]:
                    targets.update(range(ix(t) + 1, ix(t) + 7))
                    prints.add((row["month"], k))
    blocked = {
        w["origin"]
        for w in panel["initial"]["windows"]
        if targets.intersection(range(ix(w["origin"]) + 1, ix(w["origin"]) + 7))
    }
    return prints, blocked, blocked.union(parent["exclude"])


def swap(old, new):
    a, b, c, d = map(sign, [*old, *new])
    return bool(a and a == d and b == c == -a)


def pair(w, k):
    f = w["cities"][k]["forecast_pct"]
    return f["N"], f["A"]


def entry(w, k, f, prices, labels):
    t = w["origin"]
    y = labels[t, k]
    ticks = prod(2 * prices[ix(t) + i][k] + sign(f) for i in range(1, 7))
    return {
        "origin": t,
        "month": w["reference_month"],
        "city": k,
        "net": -sign(f * y),
        "adverse": -sign(f) * sign(ticks - 2000**6),
        "delta": abs(y + f / 2) - abs(y - f),
    }


def totals(rows, exclude, r):
    prints, blocked, full = exclude
    for name, items in (
        ("all", rows),
        ("other_print", [x for x in rows if (x["month"], x["city"]) not in prints]),
        ("other_period", [x for x in rows if x["origin"] not in blocked]),
        ("both_purged", [x for x in rows if x["origin"] not in full]),
    ):
        assert len(items) == r[name]["n"]
        for key in ("net", "adverse", "delta"):
            assert sum(x[key] for x in items) == pytest.approx(r[name][key], abs=1e-8)


def compare(stage, panel, dates, prices, z, labels, exclude, pairs):
    g = panel[stage]
    old, _ = decisions(g, dates, prices, 2)
    alarms = recreate(g, dates, prices, old, "B")
    batches = defaultdict(lambda: defaultdict(list))
    same = defaultdict(list)
    extras = defaultdict(list)
    moves = {}
    for i, w in enumerate(g["windows"][20:], 20):
        t = w["origin"]
        early = panel["initial"]["windows"][i]
        assert early["origin"] == t
        if stage == "revision":
            assert early["issued_on"] < w["issued_on"]
        for group in z["signal"]:
            for k in g["groups"][group]:
                before = pair(g["windows"][i - 1], k)
                n, f = now = pair(w, k)
                b = "P" in alarms.get(t, {}).get(k, {}).get("actions", "")
                prior = swap(before, now)
                current = swap(pair(early, k), now)
                net = -sign(f * labels[t, k])
                if before[1] * f < 0 and n * f < 0:
                    batches[group][t, sign(f)].append((net, prior))
                if not (b or prior or current):
                    continue
                actions = set("D")
                if b:
                    actions.update("PB")
                if prior:
                    actions.add("P")
                if current:
                    actions.add("C")
                    same[group].append(entry(w, k, f, prices, labels))
                moves.setdefault(t, {})[k] = {
                    "actions": "".join(a for a in "PBCD" if a in actions),
                    "month": w["reference_month"],
                }
                if not b:
                    for a in actions:
                        extras[group, a].append((t, k, net, f, labels[t, k]))
                        pairs[group, a][w["reference_month"], k].append(
                            [w["issued_on"], net]
                        )
    assert moves == z["rows"]
    verify_stats(z, g, labels, moves)
    for group, r in z["signal"].items():
        totals(same[group], exclude, r["same"])
        controls(
            batches[group],
            dict(r["controls"], pool=sum(map(len, batches[group].values()))),
        )
        months = [w["origin"] for w in g["windows"][0 if group == "primary" else 19 :]]
        for a in "PCD":
            check_extras(extras[group, a], months, prices, r["added"][a])
        assert r["added"]["D"]["no_bj"] == sum(
            v[2] for v in extras[group, "D"] if v[1] != "北京"
        )


def transfer(stage, g, raw, name, result, labels, prices, exclude):
    def series(s):
        key = "results" if name == "joint" else "transfer"
        return raw[s][key][name]["all"]["audit"]["ledger"]

    rows = {"prior": [], "same": []}
    cities = set(g["groups"]["joint" if name == "market52" else name])
    last = None
    for w, (t, now), (other, early) in zip(
        g["windows"][19:], series(stage), series("initial"), strict=True
    ):
        assert t == other == w["origin"]
        assert cities == now.keys() == early.keys()
        if last is not None:
            for tag, before in (("prior", last), ("same", early)):
                for k, v in now.items():
                    if swap(before[k], v):
                        rows[tag].append(
                            dict(
                                entry(w, k, v[1], prices, labels),
                                prior=before[k],
                                now=v,
                            )
                        )
        last = now
    for tag, items in rows.items():

        def key(x):
            return x["origin"], x["city"]

        for x, y in zip(
            sorted(items, key=key), sorted(result[tag]["ledger"], key=key), strict=True
        ):
            assert y == dict(x, delta=pytest.approx(x["delta"], abs=1e-8))
        totals(items, exclude, result[tag])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_streakrelay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    exclude = exclusions(load(PARENT, PARENT_SHA), panel)
    assert doc["excluded"] == list(map(sorted, exclude[1:]))
    name = "city-resale-bandbreak-20261214-v2.json"
    raw = load(name, doc["inputs"][name])["publication_proxy"]
    pairs = defaultdict(lambda: defaultdict(list))
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        compare(stage, panel, dates, prices, z, labels, exclude, pairs)
        for key, result in z["transfer"].items():
            transfer(stage, g, raw, key, result, labels, prices, exclude)
    for group, r in doc["first"].items():
        for arm, result in r.items():
            items = pairs[group, arm]
            assert len(items) == result["n"]
            assert sum(min(v)[1] for v in items.values()) == result["net"]
            assert result["repeated"] == sorted(
                [t, k, sorted(v)] for (t, k), v in items.items() if len(v) > 1
            )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
