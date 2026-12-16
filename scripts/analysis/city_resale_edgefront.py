"""Require switches from cities at least as strong on three observable horizons."""

from collections import Counter
from datetime import date
from fractions import Fraction
from itertools import pairwise
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_edgecast import PATH, decide, outside, switched
from .city_resale_overlay import LAYERS
from .run_city_cycle_stress import join


def horizons(w, cal, cities):
    m = date.fromisoformat(w["reference_month"] + "-01")
    months = [add_months(m, -i) for i in range(12)]
    if not all(q in cal and cities <= cal[q][1].keys() for q in months):
        return {}
    if max(str(cal[q][0]) for q in months) > w["issued_on"]:
        raise ValueError("unpublished comparator")
    return {
        k: tuple(prod(cal[q][1][k] for q in months[:n]) for n in (1, 3, 12))
        for k in cities
    }


def dominates(x, y, side):
    return x != y and all(side * (a - b) >= 0 for a, b in zip(x, y, strict=True))


def select(votes, others, city, h, strength, persistent):
    if not h or votes[city] != (h, h):
        return None
    peers = {j for j in others - {city} if votes[j][0] == h}
    base = strength[city]
    strong = {j for j in peers if dominates(strength[j], base, h)}
    weak = {j for j in peers if dominates(strength[j], base, -h)}
    short = {j for j in peers if dominates(strength[j][:2], base[:2], h)}
    opposite = {j for j in peers if votes[j][1] == -h}
    counts = {
        a: [len(pool & opposite), len(pool)]
        for a, pool in zip("PBC", (strong, weak, short), strict=True)
    }
    counts["D"] = [len(strong & opposite & persistent[h]), len(strong)]
    flags = "".join(a for a, v in counts.items() if switched(v))
    return {"actions": flags, "counts": counts}


def stable(cells):
    result = {-1: set(), 1: set()}
    for k, c in cells.items():
        signs = [direction(c["forecast_pct"][a]) for a in LAYERS]
        h = signs[0]
        if h and all(v == -h for v in signs[1:]):
            result[h].add(k)
    return result


def replay(g, pairs, proxy, stage, cal):
    others = set(g["groups"]["other48"])
    panel = [None] * 19 + join(proxy, stage)
    tape = []
    for w, pair, board in zip(g["windows"], pairs, panel, strict=True):
        if board and w["origin"] != board["origin"]:
            raise ValueError("unmatched dates")
        data = horizons(w, cal, w["cities"].keys()) if board else {}
        persist = stable(board["cities"]) if board else {}

        def rule(votes, pool, k, h, data=data, persist=persist):
            return select(votes, pool, k, h, data, persist)

        tape.append(decide(w, pair, others, bool(data), rule))
    return tape


def reasons(g, cal, rows):
    reference = set(g["groups"]["market16"])
    clocks = {w["origin"]: w for w in g["windows"]}
    result = {}
    for r in rows:
        bull = r["bulls"]
        if "S" not in bull or "L" in bull:
            continue
        if [b for a, b in pairwise(PATH) if a in bull and b not in bull][-1] != "Q":
            continue
        w = clocks[r["origin"]]
        m = date.fromisoformat(w["reference_month"] + "-01")
        day, prices = cal[m]
        balance = sum(direction(prices[k] - 1000) for k in reference)
        if not balance or str(day) > w["issued_on"]:
            raise ValueError("unexplained Q switch")
        branch = "local" if balance < 0 else "macro"
        z = result.setdefault(branch, {"n": 0, "net": 0, "months": Counter()})
        z["n"] += 1
        z["net"] -= r["truth"]
        z["months"][r["origin"]] += 1
    return result


def ceiling(studies):
    histograms = []
    for g in studies:
        for key in ("primary", "other48", "market16"):
            totals: Counter[Fraction] = Counter()
            for r in g["eligible"][key]:
                x, n = r["counts"]["P"]
                if n >= 4 and outside(r["origin"]):
                    totals[Fraction(x, n)] += r["net"]
            histograms.append(totals)
    levels = sorted(set.union(*(set(h) for h in histograms)), reverse=True)
    sums = [0] * len(histograms)
    best = 0
    for v in levels:
        sums = [n + h[v] for n, h in zip(sums, histograms, strict=True)]
        best = max(best, min(sums))
    return {"levels": len(levels), "best_min_net": best}


def opportunities(tape, keys):
    return [
        {
            "origin": w["origin"],
            "city": k,
            "h": c["forecast_sign"]["A"],
            "net": -c["forecast_sign"]["A"] * c["observed_sign"],
            **c["tailturn"],
        }
        for w in tape
        for k in keys
        if (c := w["cities"][k])["tailturn"] and c["tailturn"]["counts"]["P"][1] >= 4
    ]
