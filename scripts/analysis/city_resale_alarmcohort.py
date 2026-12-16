"""Separate city selection from calendar timing in post-warning calls."""

from collections import Counter, defaultdict
from math import comb
from statistics import mean

from .city_resale_edgeecho import match
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def snapshot(panel, votes, stage, i, k):
    w = panel[stage]["windows"][i]
    v = votes[stage]["windows"][i]
    x = w["cities"][k]["forecast_sign"]
    y = v["cities"][k]
    if any(w[a] != v[a] for a in CLOCK) or x["L"] != y["forecast_sign"]["L"]:
        raise ValueError("unaligned vote")
    return [x["L"], x["J"], x["A"], y["full_vote"], y["simple_vote"]]


def choose(pool, alerts):
    if not alerts <= pool.keys():
        raise ValueError("missing alarm candidate")
    b = sorted(pool, key=lambda k: (pool[k][0], pool[k][1], k))[: len(alerts)]
    c = sorted(pool, key=lambda k: (pool[k][1], pool[k][0], k))[: len(alerts)]
    return {
        k: ("P" if k in alerts else "")
        + ("B" if k in b else "")
        + ("C" if k in c else "")
        + "D"
        for k in pool
    }


def replay(panel, cal, stage, prior, votes):
    g = panel[stage]
    tape = []
    for i, w in enumerate(g["windows"]):
        end = history(cal, w, 2 if stage == "initial" else 1)[-1]
        rows = {}
        active = {
            k: r for k, r in prior.get(w["origin"], {}).items() if "P" in r["actions"]
        }
        for tag in ("primary", "other48", "market16"):
            keys = g["groups"][tag]
            for h in (-1, 1):
                alerts = {
                    k
                    for k in keys
                    if k in active and w["cities"][k]["forecast_sign"]["A"] == h
                }
                if not alerts:
                    continue
                pool = {}
                for k in keys:
                    c = w["cities"][k]
                    s = c["forecast_sign"]
                    margin = h * (cal[end][1][k] - 1000)
                    if s["A"] == s["L"] == h and margin >= 0:
                        pool[k] = (abs(c["forecast_pct"]["A"]), margin)
                actions = choose(pool, alerts)
                for k, a in actions.items():
                    old = g["windows"][i - 1]["cities"][k]["forecast_sign"]["L"]
                    r = rows[k] = {
                        "actions": a,
                        "flat": pool[k][1] == 0,
                        "prior": old == h,
                    }
                    if k not in alerts:
                        continue
                    j = i - len(active[k]["path"])
                    seq = [snapshot(panel, votes, stage, p, k) for p in (j - 1, j, i)]
                    if any(x[0] != h or x[2] != -h for x in seq[:2]):
                        raise ValueError("unmatched alert pair")
                    r["trajectory"] = seq
                    if stage == "initial":
                        match(w, panel["revision"]["windows"][i - 1])
                        r["early"] = snapshot(panel, votes, "revision", i - 1, k)
        if set(active) != {k for k, r in rows.items() if "P" in r["actions"]}:
            raise ValueError("unassigned alarm")
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def distribution(gains, n):
    counts = Counter(gains)
    win, lose, tie = [counts[v] for v in (1, -1, 0)]
    ways = Counter()
    for a in range(min(n, win) + 1):
        for b in range(min(n - a, lose) + 1):
            c = n - a - b
            if c <= tie:
                ways[a - b] += comb(win, a) * comb(lose, b) * comb(tie, c)
    if sum(ways.values()) != comb(len(gains), n):
        raise ValueError("wrong allocation count")
    return ways


def comparison(ledger, matched):
    strata = defaultdict(list)
    for r in ledger:
        key = (r["origin"], r["h"])
        if matched:
            key += (r["flat"], r["prior"])
        strata[key].append(r)
    hist = Counter({0: 1})
    events = []
    for key, rows in sorted(strata.items()):
        moves = [r for r in rows if "P" in r["actions"]]
        n = len(moves)
        if not n:
            continue
        gains = [r["net"] for r in rows]
        expected = n * sum(gains) / len(rows)
        gain = sum(r["net"] for r in moves)
        dist = distribution(gains, n)
        next_hist = Counter()
        for x, m in hist.items():
            for y, v in dist.items():
                next_hist[x + y] += m * v
        hist = next_hist
        events.append(
            {
                "key": list(key),
                "n": len(rows),
                "actions": n,
                "net": gain,
                "expected": expected,
                "range": [min(dist), max(dist)],
            }
        )
    mass = sum(hist.values())
    observed = sum(r["net"] for r in events)
    return {
        "events": events,
        "observed": observed,
        "range": [min(hist), max(hist)],
        "expected": sum(x * m for x, m in hist.items()) / mass,
        "ways": str(mass),
        "at_least": sum(m for x, m in hist.items() if x >= observed) / mass,
    }


def concentration(ledger):
    groups = defaultdict(list)
    for r in ledger:
        if "P" in r["actions"]:
            groups[r["origin"][:7]].append(r["net"])
    totals = {12 * int(t[:4]) + int(t[5:]): sum(v) for t, v in groups.items()}
    net = sum(totals.values())

    def drop(n):
        best = max(
            [
                0,
                *[
                    sum(totals.get(i, 0) for i in range(m - j, m - j + n))
                    for m in totals
                    for j in range(n)
                ],
            ]
        )
        return net - best

    return {
        "month_mean": mean(mean(r) for r in groups.values()) if groups else None,
        "drop_one": drop(1),
        "drop_six": drop(6),
        "outside": sum(
            sum(v)
            for t, v in groups.items()
            if not (
                "2019-03" <= t <= "2019-05"
                or "2021-03" <= t <= "2021-10"
                or "2023-06" <= t <= "2023-08"
            )
        ),
    }


def summarize(z):
    for tag, q in z["signal"].items():
        rows = z["audit"][tag]["ledger"]
        q.update(
            simple=comparison(rows, False),
            matched=comparison(rows, True),
            pressure=concentration(rows),
        )
