"""Historical three-month rebounds conditional on a preceding robust loss."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from math import prod

from .city_fold_harness import project
from .city_resale_lowecho import months
from .city_resale_modelclash import align

ARMS = "PDRFSAMWH"
PAIRS = tuple(a + "-L" for a in ARMS) + tuple("P-" + a for a in "BNJK") + ("L-B",)
METHODS = "VSAMW"


def scores(xs):
    if len(xs) != 27:
        raise ValueError("expected 27 months")
    old = xs[:-3]
    lo = [prod(2 * v - 1 for v in old[i : i + 3]) - 2000**3 for i in range(22)]
    hi = [prod(2 * v + 1 for v in old[i : i + 3]) - 2000**3 for i in range(19)]
    pivots = [v for v, past in zip(lo[3:], hi, strict=True) if past < 0 and v > 0]
    return {
        "V": max(pivots, default=0),
        "S": sum(max(v - 1000, 0) for v in old),
        "A": max(lo),
        "M": sum(abs(v - 1000) for v in old),
        "W": xs[-1],
    }


def weights(pool, method, budget):
    if not pool:
        return {}
    cut = sorted((r["scores"][method] for r in pool.values()), reverse=True)[
        min(len(pool), budget) - 1
    ]
    count = Counter(r["scores"][method] for r in pool.values())
    share = Fraction(
        min(len(pool), budget) - sum(n for v, n in count.items() if v > cut), count[cut]
    )
    return {
        k: share if r["scores"][method] == cut else int(r["scores"][method] > cut)
        for k, r in pool.items()
    }


def choose(pool):
    top = {a: {k for k, w in weights(pool, a, 1).items() if w == 1} for a in METHODS}
    out = {}
    for k, r in pool.items():
        a, b, c = r["last"]
        down = max(a, b, c) <= 1000
        confirm = down and c - min(a, b) > 1
        leader = k in top["V"] and r["scores"]["V"] > 0
        flags = {
            "P": leader and confirm,
            "D": leader,
            "R": leader and c - b > 1,
            "F": leader and down,
            **{key: confirm and k in top[key] for key in "SAMW"},
        }
        out[k] = "".join(a for a, v in flags.items() if v)
    return out


def rank(w, cal):
    path = months(cal, date.fromisoformat(w["reference_month"] + "-01"), w["issued_on"])
    pool = {}
    if len(path) == 27:
        for k, c in w["cities"].items():
            last, annual = path[-1][0][k][:2]
            if c["forecast_pct"]["L"] < 0 and last <= 1000 and annual < 1000:
                xs = [r[k][0] for r, _ in path]
                pool[k] = {"scores": scores(xs), "last": xs[-3:]}
    flags = choose(pool)
    return {k: {**r, "flags": flags[k]} for k, r in pool.items()}


def replay(rows, cal, main=None):
    seq, tape = [], []
    index = {}
    for w in rows:
        t = w["origin"]
        if main is None:
            pool = rank(w, cal)
            index[t] = (w, pool)
        elif t in main:
            source, pool = main[t]
            align(w, source)
            if any(
                c["forecast_pct"]["L"] != source["cities"][k]["forecast_pct"]["L"]
                for k, c in w["cities"].items()
            ):
                raise ValueError("different subset predictions")
        elif t < min(main):
            pool = {}
        else:
            raise ValueError("missing common origin")
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            v = f["L"]
            p = dict.fromkeys(ARMS, v)
            if k in pool:
                r = pool[k]
                p.update(dict.fromkeys(r["flags"], -v / 2))
                if "P" in r["flags"]:
                    p["H"] = v / 2
                tape.append(
                    {
                        "origin": t,
                        "city": k,
                        "truth": c["observed_sign"],
                        "pct": c["observed_pct"],
                        **r,
                    }
                )
            cells[k] = project(c, {**p, **{a: f[a] for a in "LBNJK"}})
        seq.append({**w, "cities": cells})
    return seq, tape, index


def budget(tape, n):
    monthly = defaultdict(dict)
    for e in tape:
        monthly[e["origin"]][e["city"]] = e
    result = {
        "months": len(monthly),
        "slots": sum(min(n, len(p)) for p in monthly.values()),
        "distinct": sum(
            len({e["scores"]["V"] for e in pool.values()}) > 1
            for pool in monthly.values()
        ),
        "positive_first": sum("D" in e["flags"] for e in tape),
        "up": sum(e["truth"] > 0 for e in tape),
        "strong": sum(e["pct"] >= 1 for e in tape),
    }
    for method in METHODS + "U":
        mass = Counter()
        strong = outside = Fraction()
        for t, pool in monthly.items():
            if method == "U":
                w = dict.fromkeys(pool, Fraction(min(n, len(pool)), len(pool)))
            else:
                w = weights(pool, method, n)
            for k, e in pool.items():
                if e["truth"] > 0:
                    mass[k] += w[k]
                    if e["pct"] >= 1:
                        strong += w[k]
                    if not ("2024-09" <= t < "2024-11" or "2025-12" <= t < "2026-05"):
                        outside += w[k]
        total = sum(mass.values())
        peak = max(mass.values(), default=0)
        result[method] = {
            "captured": float(total),
            "strong": float(strong),
            "outside": float(outside),
            "drop_city": float(total - peak),
            "top": sorted(k for k, v in mass.items() if v == peak and peak > 0),
        }
    return result
