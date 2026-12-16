"""Independently verify lagged ranks, ties, losses and conditional selection counts."""

from collections import Counter, defaultdict
from itertools import combinations
from math import prod

import pytest

from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
    verify_stats,
)
from tests.analysis.test_city_resale_gtvstreak_replay import LAST as PARENT
from tests.analysis.test_city_resale_gtvstreak_replay import SHA as PARENT_SHA

LAST = "city-resale-gtvhabit-20261216-v1.json"
SHA = "b2e1464de7331821a27674443d13e57d85d246fb26bd8615ca537a46105bed2f"


def month(m):
    return f"{m // 12:04d}-{m % 12 + 1:02d}"


def rank(w, g, k, dates, prices, n):
    if k in g["groups"]["market16"]:
        names, peer = "market16", "other48"
    else:
        names, peer = "joint", "market16"
    rows = g["groups"][names]
    market = g["groups"][peer]
    end = ix(w["reference_month"]) - 6
    quarters = []
    for j in range(end, end - 3 * n, -3):
        q = {}
        for city in rows + market:
            series = [prices.get(i, {}).get(city) for i in [j - 2, j - 1, j]]
            if not all(series):
                return None
            assert max(dates[j - 2], dates[j - 1], dates[j]) <= w["issued_on"]
            q[city] = prod(series) - 10**9
        s = sum(
            d
            for d in (-1, 1)
            if sum(d * q[city] > 0 for city in market) > len(market) / 2
        )
        quarters.append((s, q))
    active = sum(bool(s) for s, q in quarters)
    if active < n // 2:
        return None
    scores = {}
    for city in rows:
        bull = sum(s < 0 and q[city] > 0 for s, q in quarters)
        bear = sum(s > 0 and q[city] < 0 for s, q in quarters)
        scores[city] = [bull + bear, bear, bull, sum(abs(q[city]) for s, q in quarters)]
    indices = [0, 2 if w["cities"][k]["forecast_pct"]["A"] < 0 else 1, 3]
    ranks = [
        len(rows) - sorted(r[i] for r in scores.values()).index(scores[k][i])
        for i in indices
    ]
    flags = (
        "".join(a for a, r in zip("PBC", ranks, strict=True) if r <= len(rows) // 4)
        + "D"
    )
    return {
        "start": month(end - 3 * n + 1),
        "end": month(end),
        "market": active,
        "counts": scores[k],
        "ranks": ranks,
        "actions": flags,
    }


def verify_counts(cases, r, arm, months):
    buckets = defaultdict(list)
    for t, k, h, flags, net in cases:
        buckets[t, h].append((net, arm in flags))
    totals = Counter({0: 1})
    alternatives = 0
    for entries in buckets.values():
        n = sum(active for v, active in entries)
        outcomes = Counter(
            sum(v for v, active in group) for group in combinations(entries, n)
        )
        alternatives += int(sum(outcomes.values()) > 1)
        updated = Counter()
        for a, b in totals.items():
            for score, w in outcomes.items():
                updated[a + score] += b * w
        totals = updated
    assert alternatives == r["alternatives"]
    assert sorted([v, w] for v, w in totals.items()) == r["distribution"]
    skipped = [v for t, k, h, f, v in cases if arm not in f]
    assert [len(skipped), sum(skipped)] == r["unselected"]
    assert (
        sum(v for t, k, h, f, v in cases if arm in f and k != "北京") == r["outside_bj"]
    )
    assert (
        min(
            sum(v for t, k, h, f, v in cases if arm in f and t not in months[i : i + 6])
            for i in range(len(months) - 5)
        )
        == r["drop_six"]
    )


def verify(g, prior, z, labels, dates, prices, n, once):
    moves = {}
    records = defaultdict(list)
    for w in g["windows"]:
        t = w["origin"]
        for k, r in prior["rows"].get(t, {}).items():
            if "P" not in r["actions"]:
                continue
            local = rank(w, g, k, dates, prices, n)
            if not local:
                continue
            moves.setdefault(t, {})[k] = local
            h = sign(w["cities"][k]["forecast_pct"]["A"])
            net = -h * sign(labels[t, k])
            group = next(a for a in z["signal"] if k in g["groups"][a])
            records[group].append((t, k, h, local["actions"], net))
            for arm in local["actions"]:
                once[group, arm, k, w["reference_month"]].append((w["issued_on"], net))
    assert moves == z["rows"]
    verify_stats(z, g, labels, moves)
    for group, rec in z["signal"].items():
        seq = g["windows"][0 if group == "primary" else 19 :]
        for arm, r in rec["selection"].items():
            verify_counts(records[group], r, arm, [w["origin"] for w in seq])


def verify_history_filter(g, parent, z, prices, stage):
    """Post-hoc control: does a pure data-start cutoff reproduce arm D?"""
    t_months = {w["origin"]: ix(w["reference_month"]) for w in g["windows"]}
    for group in z["signal"]:
        pool = set(g["groups"]["other48"] + g["groups"]["market16"])
        if group != "market16":
            pool.update(g["groups"]["primary"])
        missing, kept = [], []
        for r in parent["audit"][group]["ledger"]:
            if "P" not in r["actions"]:
                continue
            t, k = r["origin"], r["city"]
            m = t_months[t]
            complete = all(
                pool <= prices.get(i, {}).keys() for i in range(m - 65, m - 5)
            )
            assert complete == (k in z["rows"].get(t, {}))
            (kept if complete else missing).append((t, r["net"]))
        if missing and kept:
            assert max(missing)[0] < min(kept)[0]
        if group == "other48":
            assert len(missing) == 34
            time_only = sum(v for t, v in kept if t[:4] not in ("2019", "2020"))
            assert time_only == (0 if stage == "initial" else -2)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_gtvhabit():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    prior = load(PARENT, PARENT_SHA)["publication_proxy"]
    panel, dates, prices = context(doc)
    for tag, n in (("base", 12), ("long", 20)):
        once = defaultdict(list)
        for stage, g in panel.items():
            z = doc["publication_proxy"][stage]
            labels = outcomes(stage, g, prices, dates)
            if n == 20:
                verify_history_filter(g, prior[stage], z[tag], prices, stage)
            verify(
                g,
                prior[stage],
                z if n == 12 else z[tag],
                labels,
                dates,
                prices,
                n,
                once,
            )
        for group, arms in doc["earliest"][tag].items():
            for a, r in arms.items():
                nets = [min(v)[1] for p, v in once.items() if p[:2] == (group, a)]
                assert r == [len(nets), sum(nets)]
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
