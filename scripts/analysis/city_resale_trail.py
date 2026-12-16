"""Assess fresh reversals with the published prefixes of unfinished calls."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
from itertools import pairwise
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired

ARMS = "NBDVLPFC"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def action(n, previous, other, past, ticks):
    p = dict.fromkeys(ARMS, n)
    side = direction(n)
    if side * previous != -1:
        return p, None
    if len(past) != 5 or len(ticks) != 5:
        raise ValueError("incomplete trail")
    paths = [direction(prod(ticks[-h:]) - 1000**h) for h in range(1, 6)]
    support = [a == b == previous for a, b in zip(past, paths, strict=True)]
    majority = other == previous
    agree = sum(support) >= 3
    tests = {
        "B": majority and agree,
        "D": True,
        "V": majority,
        "L": agree,
        "P": majority and paths.count(previous) >= 3,
        "F": majority and past.count(previous) >= 3,
        "C": majority and support[2],
    }
    for a, delay in tests.items():
        if delay:
            p[a] = -n / 2
    return p, {"votes": sum(support), "peer": majority, "path": paths, "old": past}


def predict(cal, ids, info, history, values):
    m = date.fromisoformat(info["reference_month"] + "-01")
    t = date.fromisoformat(info["origin"]).replace(day=1)
    prior = add_months(t, -1)
    needed = [add_months(m, -h) for h in range(1, 6)]
    if not m < t or (history and max(history) != prior):
        raise ValueError("misaligned trail clock")
    if not history or min(history) > needed[-1]:
        return {k: (dict.fromkeys(ARMS, n), None) for k, n in values.items()}
    sides = Counter()
    for k, n in values.items():
        sides[ids[k]] += direction(n)
    total = sum(sides.values())
    result = {}
    for k, n in values.items():
        past = [history[q][k] for q in needed]
        ticks = prices(cal, m, k, 5, info["issued_on"])
        peer = direction(total - sides[ids[k]])
        result[k] = action(n, history[prior][k], peer, past, ticks)
    return result


def replay(windows, clock, book, ids, train):
    rows = []
    history = {}
    for w in windows:
        t = w["origin"]
        values = {k: c["forecast_pct"]["N"] for k, c in w["cities"].items()}
        calls = predict(book, ids, clock[t], history, values)
        history[date.fromisoformat(t).replace(day=1)] = {
            k: direction(n) for k, n in values.items()
        }
        cells = {}
        for k, (p, trail) in calls.items():
            cells[k] = {**project(w["cities"][k], p), "trail": trail}
        rows.append({"origin": t, "cities": cells})
    # Scoring only: never expose the previous completed outcome to predict().
    for old, new in pairwise(rows):
        for k, c in new["cities"].items():
            before = old["cities"][k]
            c["pair"] = (before["forecast_sign"]["N"], before["observed_sign"])
    return rows


def audit(rows):
    by = defaultdict(list)
    events = {}
    for w in rows:
        for k, c in w["cities"].items():
            if "pair" not in c:
                continue
            n, y = c["pair"]

            def state(a, b):
                return "zero" if not a * b else "turn" if a * b < 0 else "stay"

            a = state(n, c["forecast_sign"]["N"])
            b = state(y, c["observed_sign"])
            by[a + ":" + b].append(c)
            if c["trail"] is None:
                continue
            v = c["trail"]
            by["votes_" + str(v["votes"]) + "_" + str(int(v["peer"]))].append(c)
            if c["forecast_sign"]["B"] != c["forecast_sign"]["N"]:
                events.setdefault(w["origin"], {})[k] = {
                    **v,
                    "truth": b,
                    "n": c["forecast_sign"]["N"],
                    "y": c["observed_sign"],
                }
    return {
        "events": events,
        "strata": {
            tag: {
                "n": len(cs),
                "misses": sum(
                    c["forecast_sign"]["N"] != c["observed_sign"] for c in cs
                ),
                "B-N": paired(cs, "B", "N"),
                "V-N": paired(cs, "V", "N"),
            }
            for tag, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    pairs = stats["joint"]["all"]["pairs"]
    for a in "VLPFC":
        checks["beat_" + a] = pairs["B-" + a]["net"] > 0
    return {}
