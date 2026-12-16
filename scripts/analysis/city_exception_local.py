"""Separate city-specific disagreement from the forecast for the entire month."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from itertools import groupby
from math import prod

from .city_direction import direction
from .city_pmi_once import prices

ARMS = "NBDRFAOGH"


def opposed(cal, m, k, day, s):
    ticks = prices(cal, m, k, 3, day)
    return (prod(2 * x + s for x in ticks) - 2000**3) * s < 0


def calls(n, q, resale, new):
    p = dict.fromkeys(ARMS, n)
    if not q:
        return p
    if not n:
        raise ValueError("neutral forecast has an exception score")
    plus = q["B"] > q["D"]
    both = resale and new
    old = q["B"] > 0.5
    use = {
        "B": plus and both,
        "D": both,
        "R": plus and resale,
        "F": plus and new,
        "A": both and q["A"] > q["D"],
        "O": old,
        "G": old and plus and both,
    }
    for arm, active in use.items():
        if active:
            p[arm] = -n / 2
    if use["B"]:
        p["H"] = n / 2
    return p


def project(row, actions):
    cells = {}
    for k, c in row["cities"].items():
        n = c["forecast_pct"]["N"]
        p = actions[k] if k in actions else dict.fromkeys(ARMS, n)
        p = {**p, "U": c["forecast_pct"]["U"]}
        cells[k] = {
            **c,
            "forecast_pct": p,
            "forecast_sign": {a: direction(q) for a, q in p.items()},
        }
    return {"origin": row["origin"], "cities": cells}


def replay(windows, history, clock, books):
    rows = []
    for w, h in zip(windows, history, strict=True):
        t = w["origin"]
        day = clock[t]["issued_on"]
        if t != h["origin"] or day != h["issued_on"]:
            raise ValueError("different ranking clock")
        m = date.fromisoformat(clock[t]["reference_month"] + "-01")
        actions = {}
        for k, q in h["scores"].items():
            n = w["cities"][k]["forecast_pct"]["N"]
            flags = [opposed(cal, m, k, day, direction(n)) for cal in books]
            actions[k] = calls(n, q, *flags)
        rows.append(project(w, actions))
    return rows


def quota(items):
    left = sum(g > 0 for _, g in items)
    net = Fraction()
    for _, group in groupby(sorted(items, reverse=True), key=lambda q: q[0]):
        if not left:
            break
        signs = [g for _, g in group if g]
        if signs:
            take = min(left, len(signs))
            net += Fraction(sum(signs) * take, len(signs))
            left -= take
    return net


def diagnostics(rows, history, groups):
    evidence = defaultdict(Counter)
    truth = Counter()
    for row, h in zip(rows, history, strict=True):
        bins = defaultdict(list)
        for k, q in h["scores"].items():
            c = row["cities"][k]
            f = c["forecast_sign"]
            s = f["N"]
            gain = -s * c["observed_sign"]
            if q["B"] > q["D"]:
                bucket = "both" if f["B"] != s else "missing_confirmation"
            else:
                bucket = "price_only" if f["D"] != s else "neither"
            item = evidence[bucket]
            item["n"] += 1
            item["net"] += gain
            item["corrected"] += int(gain == 1)
            item["spoiled"] += int(gain == -1)
            bins[groups[k], s].append(
                (q["B"] - q["D"], -abs(c["forecast_pct"]["N"]), gain)
            )
        for items in bins.values():
            total = sum(g for _, _, g in items)
            truth["level"] += max(0, total)
            truth["plus_delta"] += sum(
                g for d, _, g in items if total + 2 * len(items) * d > 0
            )
            truth["quota_delta"] += quota([(d, g) for d, _, g in items])
            truth["quota_weak"] += quota([(w, g) for _, w, g in items])
            truth["errors"] += sum(g > 0 for _, _, g in items)
    return {
        "evidence": dict(evidence),
        "retrospective_only": {k: float(v) for k, v in truth.items()},
    }
