"""Identify direction changes caused by the incoming versus the outgoing price."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from fractions import Fraction
from math import prod

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_churn import switches
from .city_reversal_metrics import paired

ARMS = "NBDLCFV"
PAIRS = (
    tuple(a + "-N" for a in ARMS[1:])
    + tuple("B-" + a for a in ARMS[2:])
    + tuple(a + "-D" for a in "LCFV")
)


def covered(lo, hi, intervals):
    """Does the union of (left,right] ranges include the entire closed input?"""
    end = None
    for left, right in sorted(intervals):
        if left >= right:
            continue
        if end is None:
            if left < lo <= right:
                end = right
        elif left <= end:
            end = max(end, right)
    return end is not None and end >= hi


def certain(ticks, side):
    def bounds(v):
        low, high = Fraction(2 * v - 1, 2000), Fraction(2 * v + 1, 2000)
        return (low, high) if side == 1 else (1 / high, 1 / low)

    (a, b), (c, d), (e, f), (g, _) = map(bounds, ticks)
    if g <= 1:
        return False
    # In the oriented coordinate x = (second * third)^side, d alone must
    # work at its weakest endpoint. If x fails, a*x must work for every a.
    cut = 1 / g
    return covered(c * e, d * f, [(cut, 1), (cut / a, 1 / b)])


def classify(ticks, s):
    def support(q):
        return s * (prod(q) - 1000 ** len(q)) > 0

    before = support(ticks[:3])
    drop = support(ticks[1:3])
    add = support(ticks)
    after = support(ticks[1:])
    fresh = (not before and add) or (not drop and after)
    robust = certain(ticks, s)
    if robust and not fresh:
        raise ValueError("unmatched confirmation interval")
    return {
        "before": before,
        "drop": drop,
        "add": add,
        "after": after,
        "fresh": fresh,
        "certain": robust,
    }


def decide(n, peer, ticks):
    s = direction(n)
    p = dict.fromkeys(ARMS, n)
    d = sum(peer) <= min(0, min(peer))
    if d:
        p["D"] = -n / 2
    if not ticks:
        return p, None
    state = classify(ticks, s)
    for a, delay in {
        "B": d and not state["fresh"],
        "L": not state["fresh"],
        "C": d and s * (ticks[-1] - 1000) <= 0,
        "F": d and s * (ticks[-1] - ticks[0]) <= 0,
        "V": d and not state["certain"],
    }.items():
        if delay:
            p[a] = -n / 2
    return p, {**state, "ticks": ticks, "D": d}


def replay(windows, clock, book, ids, train):
    data, cal = book
    stage = data[0]
    rows = []
    for w, old, now in switches(windows, data, ids):
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        cells = {}
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            s = now[k]
            p, detail = dict.fromkeys(ARMS, n), None
            if s * old[k] < 0:
                peer = [s * (now[j] - old[j]) for j in now if ids[j] != ids[k]]
                ticks = (
                    prices(cal, m, k, 4, info["issued_on"])
                    if stage == "revision"
                    else None
                )
                p, detail = decide(n, peer, ticks)
            cells[k] = {**project(c, p), "window": detail}
        rows.append({"origin": t, "cities": cells})
    return rows


def audit(rows):
    by = defaultdict(list)
    events = {}
    for w in rows:
        for k, c in w["cities"].items():
            q = c.get("window")
            if not q or not q["D"]:
                continue
            for tag in ("before", "drop", "add", "after", "fresh", "certain"):
                if q[tag]:
                    by[tag].append(c)
            by["raw_" + str(int(q["before"])) + str(int(q["after"]))].append(c)
            if q["fresh"] and not q["certain"]:
                by["ambiguous"].append(c)
            events.setdefault(w["origin"], {})[k] = {
                **q,
                "s": c["forecast_sign"]["N"],
                "y": c["observed_sign"],
            }
    return {
        "events": events,
        "slices": {tag: paired(cs, "D", "N") for tag, cs in by.items()},
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]["pairs"]
    for a in "LCFV":
        checks["beat_" + a] = g["B-" + a]["net"] > 0
    return {}
