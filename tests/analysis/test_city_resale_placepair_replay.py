"""Independent frozen-input replay for placepair."""

from collections import Counter
from itertools import combinations
from math import prod
from statistics import mean

import pytest

from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_depositplace_replay import CENTRES
from tests.analysis.test_city_resale_depositplace_replay import LAST as PARENT
from tests.analysis.test_city_resale_depositplace_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-placepair-20261216-v1.json"
SHA = "36df661506beed4401bb61525621dde8f9680bf0f0383b71d118ba52436bcc43"


def recompute(paths, vals, regions):
    votes = {}
    confirmed = []
    for p, keys in regions.items():
        score = 0
        for a, b in combinations(keys, 2):
            if (a in CENTRES) == (b in CENTRES):
                continue

            def better(i, j, start):
                return prod(x - 0.5 for x in paths[i][start : start + 3]) > prod(
                    x + 0.5 for x in paths[j][start : start + 3]
                )

            if better(a, b, 3):
                hi, lo = a, b
            elif better(b, a, 3):
                hi, lo = b, a
            else:
                continue
            side = 1 if hi in CENTRES else -1
            score += side
            if sign(vals[a]) * sign(vals[b]) == 1 and better(hi, lo, 0):
                k, r = (lo, hi) if vals[a] > 0 else (hi, lo)
                confirmed.append((p, k, r, side))
        votes[p] = sign(score)
    chosen = {a: set() for a in "PBCD"}
    pairs = []
    for p, k, r, side in confirmed:
        if sign(paths[k][-1] - 1000) != 0 and (paths[k][-1] - 1000) * vals[k] < 0:
            chosen["C"].add(k)
        count = sum(v for place, v in votes.items() if place != p)
        if side * count <= 0:
            continue
        pairs.append([k, r, count])
        chosen["B"].add(k)
        if abs(vals[k]) != abs(vals[r]):
            chosen["D"].add(min((k, r), key=lambda j: abs(vals[j])))
    chosen["P"] = chosen["B"] & chosen["C"]
    moves = {
        k: {
            "actions": "".join(a for a, items in chosen.items() if k in items),
            "last": sign(paths[k][-1] - 1000),
        }
        for k in set.union(*chosen.values())
    }
    return moves, sorted(pairs)


def audit(target, rows, pairs, labels, calls, keys, late):
    scores = Counter()
    diffs = []
    potential = Counter()
    for t, batch in pairs.items():
        if (t >= "2019-10") != late:
            continue
        monthly = []
        for k, r, _ in batch:
            if k not in keys:
                continue
            v = labels[t, k]
            u = labels[t, r]
            h = sign(calls[t, k])
            scores[["wrong", "tie", "right"][1 + sign(u - v) * h]] += 1
            x = -h * sign(v)
            y = -h * sign(u)
            if 0 in (x, y):
                scores["flat"] += 1
            elif x == y:
                scores["both_wrong" if x == 1 else "both_correct"] += 1
            else:
                scores["saved" if x == 1 else "lost"] += 1
            weight = (
                1
                if abs(calls[t, k]) > abs(calls[t, r])
                else 0
                if abs(calls[t, k]) < abs(calls[t, r])
                else 0.5
            )
            monthly.append(weight * (x - y))
        if monthly:
            diffs.append(mean(monthly))
        for k, m in rows[t].items():
            if k in keys and "B" in m["actions"]:
                h = sign(calls[t, k])
                potential[t, h, m["last"]] -= sign(labels[t, k]) * h
    assert target["pairs"] == scores and len(diffs) == target["months"]
    assert (
        target["vs_small"] == pytest.approx(mean(diffs))
        if diffs
        else target["vs_small"] is None
    )
    assert sum((+potential).values()) == target["ceiling"]


def check(g, z, regions, prices, dates, lag):
    labels, calls, rows, pairs = {}, {}, {}, {}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        vals = {}
        for k, r in w["cities"].items():
            labels[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            vals[k] = calls[t, k] = r["forecast_pct"]["A"]
        if t < "2013-05" or any(len(prices[j]) < 68 for j in range(m - 5, m + 1)):
            continue
        paths = {k: [prices[j][k] for j in range(m - 5, m + 1)] for k in vals}
        moves, matched = recompute(paths, vals, regions)
        if moves:
            rows[t] = moves
        if matched:
            pairs[t] = matched
    assert rows == z["rows"] and pairs == z["pairs"]
    verify_stats(z, g, labels, rows)
    for name, q in z["signal"].items():
        for key in ("early", "late"):
            audit(
                q["contrast"][key],
                rows,
                pairs,
                labels,
                calls,
                g["groups"][name],
                key == "late",
            )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_placepair():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    regions = read("city-resale-ridership-source-20261214-v1.json")["regions"]
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        check(base[s], doc["publication_proxy"][s], regions, prices, dates, lag)
