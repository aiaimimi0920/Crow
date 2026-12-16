"""Cancel the intermediate reported count before comparing equal alert budgets."""

from collections import defaultdict
from fractions import Fraction
from itertools import combinations

from .city_resale_bullmix import dedup
from .city_resale_demand35 import assess, plan, qualify
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_synthrate import capped


def features(r):
    return {
        "P": Fraction(r["est"], r["prior"]),
        "B": Fraction(r["reported"], r["prior"]),
        "C": Fraction(r["est"], r["reported"]),
        "D": r["cap"],
    }


def select(rows):
    grouped = defaultdict(list)
    for r in rows:
        r["actions"] = ""
        if r["prior"] is not None:
            grouped[r["origin"]].append(r)
    active = {}
    for t, batch in grouped.items():
        if len(batch) < 2:
            continue
        active[t] = batch
        for arm in "PBCD":
            best = min(batch, key=lambda r, a=arm: (-features(r)[a], r["city"]))
            best["actions"] += arm
    return active


def concordance(active):
    result = {}
    for t, batch in active.items():
        counts = {a: [0, 0, 0, 0] for a in "PBCD"}
        for x, y in combinations(batch, 2):
            if x["y"] == y["y"]:
                continue
            hi, lo = (x, y) if x["y"] > y["y"] else (y, x)
            u, v = features(hi), features(lo)
            for a, row in counts.items():
                points = int(u[a] > v[a]) + int(u[a] >= v[a])
                row[0] += points
                row[1] += 2
                if hi["net"] > 0 > lo["net"]:
                    row[2] += points
                    row[3] += 2
        result[t] = counts
    return result


def replay(panel, old, cal, prior, book, span, mirror):
    results = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        caps = capped(tape, g["groups"], span[s], mirror[s])
        times, parts = plan(tape, s, book, cal, caps, g["groups"])
        if times != prior[s]["timeline"]:
            raise ValueError("different available releases")
        batches = {a: select(part) for a, part in parts.items()}
        targets = labels(g["windows"], cal)
        z = results[s] = {"checks": {"independent": False}, "timeline": times}
        for a in GROUPS:
            q = z[a] = assess(tape, parts[a], prior[s][a], targets, cal)
            q["concordance"] = concordance(batches[a])
    for a in GROUPS:
        pair = dedup([r for z in results.values() for r in z[a]["ledger"]], "P")
        for z in results.values():
            z[a]["paired"] = pair
            z["checks"][a] = qualify(z[a])
    return results
