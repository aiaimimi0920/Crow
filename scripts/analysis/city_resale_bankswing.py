"""Separate changes in relative strength from crossing zero in housing returns."""

from collections import Counter
from fractions import Fraction
from statistics import fmean

from .city_direction import direction
from .city_resale_origintrace import apply
from .city_resale_pathbound import partition
from .city_resale_votetwin import CLOCK


def vote(n, x):
    val = round(x * n / 0.6)
    if n <= 0 or abs(val) > n or (n - val) % 2 or abs(0.6 * val / n - x) > 1e-12:
        raise ValueError("unrecoverable vote")
    return val


def candidate(a, v):
    n = v["n"]
    h = direction(a)
    if not h:
        raise ValueError("missing direction")
    c, d = (vote(n, v[b]) for b in ("local", "overall"))
    r = Fraction(h * (d - c), 2 * n)
    y = Fraction(-h * c, n)
    scale = abs(Fraction(str(a)))
    tests = (min(r, y), r, y, r * 2 - y)
    return {
        "R": str(r),
        "Y": str(y),
        "r": str(r / scale),
        "y": str(y / scale),
        "actions": "".join(b for b, x in zip("PBCD", tests, strict=True) if 2 * x > 1),
    }


def replay(windows, tape, prior):
    out = []
    for w, source in zip(windows, tape, strict=True):
        t = w["origin"]
        if source["origin"] != t or source["moves"] != prior.get(t, [None, {}])[1]:
            raise ValueError("different rank history")
        rows = {
            k: candidate(w["cities"][k]["forecast_pct"]["A"], v)
            for k, v in source["moves"].items()
        }
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        out.append({**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows})
    return out


def bounds(ledger, primary):
    out = {}
    for part, first in (("all", ""), ("late", "2022-01")):
        rows = [
            v
            for v in ledger
            if v["origin"] >= first and max(Fraction(v[k]) for k in "RY") > 0
        ]
        record = out[part] = {"n": len(rows)}
        for keys in ("RY", "ry"):
            coords = [tuple(Fraction(v[k]) for k in keys) for v in rows]
            levels = [
                {v: i for i, v in enumerate(sorted({x[j] for x in coords}))}
                for j in (0, 1)
            ]
            ranks = [
                dict(v, i=levels[0][x], j=levels[1][y])
                for v, (x, y) in zip(rows, coords, strict=True)
            ]
            q = record[keys] = {
                tag: partition(ranks, ("i", "j"), split)
                for tag, split in (("single", ()), ("side", ("h",)))
            }
            if primary:
                q["cost"] = {
                    v["origin"]: [
                        w["origin"]
                        for w in ranks
                        if w["net"] == -1 and w["i"] >= v["i"] and w["j"] >= v["j"]
                    ]
                    for v in ranks
                    if v["net"] == 1
                }
    return out


def decompose(tape):
    months = {}
    years = Counter()
    for w in tape:
        t = w["origin"]
        if t < "2022-01":
            continue
        n = 0
        total = Counter()
        outcomes = Counter()
        for i, j, a, b in w["pairs"]:
            if a == b:
                continue
            x, y = [w["cities"][k] for k in ((i, j) if a > 0 else (j, i))]
            side = x["observed_sign"] * y["observed_sign"]
            key = {1: "same", -1: "opposite", 0: "flat"}[side]
            total[key] += x["observed_pct"] - y["observed_pct"]
            outcomes[key] += 1
            if side < 0:
                outcomes["net"] += x["observed_sign"]
            n += 1
        if n:
            months[t] = {
                "n": n,
                "outcomes": dict(outcomes),
                "effect": {k: total[k] / n for k in ("same", "opposite", "flat")},
            }
            years[t[:4]] += outcomes["net"]
    return {
        "months": months,
        "years": dict(years),
        "net_after_best": sum(years.values()) - max(years.values(), default=0),
        "effect": {
            k: fmean(r["effect"][k] for r in months.values())
            for k in ("same", "opposite", "flat")
        }
        if months
        else None,
    }
