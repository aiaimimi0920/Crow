"""Cross-check paired monthly vintages and the consensus overlay."""

from bisect import bisect_left
from datetime import date
from itertools import combinations
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_nineturn_replay import LAST as PARENT
from tests.analysis.test_city_resale_nineturn_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_nineturn_replay import sequence, weekly
from tests.analysis.test_city_resale_pathswap_replay import verify_stats
from tests.analysis.test_city_resale_pathvolume_replay import by_date, reports

LAST = "city-resale-ninebreadth-20261216-v1.json"
SHA = "27193826054b4f39e44cedf7ed2c3241ae873e5ad2244fe995aa62a0227e1320"


def pair(items, day):
    bins = {}
    for r in items:
        if r["status"] != "candidate":
            continue
        ready = max(by_date(r), r["visible"], r["linked"])
        if ready >= day:
            continue
        month = ix(r["issued"])
        if r["month"] != month % 12 + 1:
            month -= 1
        assert month % 12 + 1 == r["month"]
        bins.setdefault(month, []).append((r["issued"], ready, r["id"], r["rows"]))
    if not bins:
        return None
    j = max(bins)
    if ix(day) - j not in (0, 1) or j - 1 not in bins:
        return None
    a, b = max(bins[j - 1]), max(bins[j])
    if (date.fromisoformat(day) - date.fromisoformat(b[0])).days > 35:
        return None
    shared = {
        k
        for k in a[3]
        if k in b[3]
        and all((q[3][k][2] or 0) > 0 and q[3][k][4] is not None for q in (a, b))
    }
    if len(shared) < 5:
        return None
    falls = sorted(k for k in shared if max(a[3][k][4], b[3][k][4]) < 0)
    return {
        "source": "boc",
        "ids": [a[2], b[2]],
        "common": sorted(shared),
        "falls": falls,
        "down": len(falls) > len(shared) // 2,
    }


def rebuild(g, s, valid, items, dates, prices):
    moves, labels, waves = {}, {}, {}
    for w in g["windows"]:
        t, issued = w["origin"], w["issued_on"]
        m = ix(t) - (2 if s == "initial" else 1)
        assert (
            ix(w["reference_month"])
            == m
            == max(j for j, v in dates.items() if v <= issued)
        )
        assert issued == (t if s == "initial" else dates[m])
        for k in w["cities"]:
            labels[t, k] = (
                prod(prices[ix(t) + j][k] for j in range(1, 7)) - 10**18
            ) / 10**16
        if t[:4] < "2020":
            info = pair(items, issued)
            if info is None:
                continue
        else:
            v = sequence(valid, issued)
            if not v or len(v["ids"]) < 4:
                continue
            info = {
                "source": "nine" if v["cities"] == 9 else "later",
                "ids": v["ids"],
                "down": v["sign"] == -1,
            }
        price = calls = True
        bull = [k for k, c in w["cities"].items() if sign(c["forecast_pct"]["A"]) > 0]
        for name in ("joint", "market16"):
            group = g["groups"][name]
            calls &= sum(k in bull for k in group) > len(group) // 2
            price &= (
                sum(prod(prices[m - j][k] for j in range(3)) > 10**9 for k in group)
                > len(group) // 2
            )
        flags = ""
        if price and calls and info["down"]:
            flags += "P"
        if price and info["down"]:
            flags += "B"
        if price and calls:
            flags += "C"
        if calls and info["down"]:
            flags += "D"
        info.update(price=price, calls=calls, actions=flags)
        waves[t] = info
        if bull:
            moves[t] = dict.fromkeys(bull, info)
    return moves, labels, waves


def split_count(values, n, net):
    # Meet in the middle: enumerate left and right independently, including ties.
    q = len(values) // 2
    total = at_least = 0
    for i in range(max(0, n - (len(values) - q)), min(n, q) + 1):
        right = sorted(map(sum, combinations(values[q:], n - i)))
        for left in combinations(values[:q], i):
            total += len(right)
            at_least += len(right) - bisect_left(right, net - sum(left))
    return total, at_least


def summary(z, g, waves, labels, moves):
    lookup = {w["origin"]: w["cities"] for w in g["windows"]}
    for group, record in z["signal"].items():
        for src in ("boc", "nine", "later"):
            expected = record[src]
            months = {}
            changed = []
            selected = []
            for t, q in waves.items():
                if q["source"] != src or not (q["price"] and q["calls"]):
                    continue
                names = set(g["groups"][group]).intersection(moves.get(t, {}))
                months[t] = -sum(sign(labels[t, k]) for k in names)
                if q["down"]:
                    selected.append(months[t])
                    for k in names:
                        y = labels[t, k]
                        f = lookup[t][k]["forecast_pct"]["A"]
                        changed.append(abs(y + f / 2) - abs(y - f))
            total, at_least = split_count(
                list(months.values()), len(selected), sum(selected)
            )
            assert expected["months"] == months
            assert expected["n"] == len(selected) and expected["calls"] == len(changed)
            assert abs(expected["delta"] - fsum(changed)) < 1e-10
            assert expected["net"] == sum(selected)
            assert expected["drop"] == sum(selected) - max(selected, default=0)
            assert expected["total"] == total
            assert expected["at_least"] == at_least


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_ninebreadth_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    valid = weekly(doc)
    items = reports(doc, "PULSE") + reports(doc, "CLOSE")

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, g in panel.items():
        z = doc["publication_proxy"][s]
        moves, labels, waves = rebuild(g, s, valid, items, dates, prices)
        assert moves == z["rows"] and waves == z["waves"]
        verify_stats(z, g, labels, moves)
        summary(z, g, waves, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
