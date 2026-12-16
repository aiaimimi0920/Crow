"""Rank historical upside with present resilience under unchanged monthly budgets."""

from collections import Counter, defaultdict
from fractions import Fraction

import numpy as np

from .city_fold_harness import project
from .city_paired_study import month_counts
from .city_resale_lowpivot import weights

ARMS = "PDRFGIH"
PAIRS = tuple(a + "-L" for a in ARMS) + tuple("P-" + a for a in "BNJK") + ("L-B",)


def ranks(pool, method):
    counts = Counter(e["scores"][method] for e in pool.values())
    ahead = 0
    table = {}
    for value, n in sorted(counts.items(), reverse=True):
        table[value] = (2 * ahead + n - 1, ahead + n)
        ahead += n
    return {k: table[e["scores"][method]] for k, e in pool.items()}


def blend(pool):
    s, w = ranks(pool, "S"), ranks(pool, "W")
    out = {}
    for k, r in pool.items():
        a, i = s[k]
        b, j = w[k]
        scores = {
            "S": r["scores"]["S"],
            "W": r["scores"]["W"],
            "C": -a - b,
            "X": -max(a, b),
            "Y": -(1 + a) * (1 + b),
        }
        out[k] = {"scores": scores, "worst": [i, j], "flags": ""}
    if len(pool) < 16:
        return out
    first = {a: weights(out, a, 1) for a in "CXYSW"}
    for k, r in out.items():
        ok = max(r["worst"]) <= 3
        c, x, y, single, weak = [first[a][k] == 1 for a in "CXYSW"]
        r["flags"] = "".join(
            a
            for a, on in zip(
                "PDRFGI", (c and ok, c, x and ok, y and ok, single, weak), strict=True
            )
            if on
        )
    return out


def replay(rows, tape, main=None):
    groups = defaultdict(dict)
    for e in tape:
        groups[e["origin"]][e["city"]] = e
    seq, log, index = [], [], {}
    for w in rows:
        t = w["origin"]
        pool = groups[t]
        if main is None:
            result = blend(pool)
            index[t] = result
        else:
            result = main[t] if t in main or pool else {}
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            v = f["L"]
            p = dict.fromkeys(ARMS, v)
            if k in pool:
                x = result[k]
                if any(x["scores"][a] != pool[k]["scores"][a] for a in "SW"):
                    raise ValueError("different subset rank input")
                p.update(dict.fromkeys(x["flags"], -v / 2))
                if "P" in x["flags"]:
                    p["H"] = v / 2
                log.append(
                    {
                        "origin": t,
                        "city": k,
                        "truth": c["observed_sign"],
                        "pct": c["observed_pct"],
                        **x,
                    }
                )
            cells[k] = project(c, {**p, **{a: f[a] for a in "LBNJK"}})
        seq.append({**w, "cities": cells})
    return seq, log, index


def alerts(days, events, n):
    monthly = defaultdict(dict)
    for e in events:
        if e["origin"] >= days[0]:
            monthly[e["origin"]][e["city"]] = e
    methods = "SWCXYU"
    mass = {a: Counter() for a in methods}
    strong = Counter()
    outside = Counter()
    overlap = Counter()
    deltas = []
    slots = 0
    for t in days:
        pool = monthly[t]
        slots += min(n, len(pool))
        w = {a: weights(pool, a, n) for a in methods[:-1]}
        w["U"] = (
            dict.fromkeys(pool, Fraction(min(n, len(pool)), len(pool))) if pool else {}
        )
        hits = Counter()
        for k, e in pool.items():
            if e["truth"] <= 0:
                continue
            s, b = w["S"][k], w["W"][k]
            both = min(s, b)
            overlap.update(
                {
                    "both": both,
                    "only_S": s - both,
                    "only_W": b - both,
                    "neither": 1 - max(s, b),
                }
            )
            for a in methods:
                v = w[a][k]
                hits[a] += v
                mass[a][k] += v
                if e["pct"] >= 1:
                    strong[a] += v
                if not ("2024-09" <= t < "2024-11" or "2025-12" <= t < "2026-05"):
                    outside[a] += v
        deltas.append([float(hits["C"] - hits[a]) for a in "SW"])
    out = {"slots": slots, "overlap": {a: float(v) for a, v in overlap.items()}}
    for a in methods:
        total = sum(mass[a].values())
        peak = max(mass[a].values(), default=0)
        out[a] = {
            "captured": float(total),
            "strong": float(strong[a]),
            "outside": float(outside[a]),
            "drop_city": float(total - peak),
            "top": sorted(k for k, v in mass[a].items() if v == peak and v > 0),
        }
    out["intervals"] = {}
    for length in (12, 24):
        draws = month_counts(tuple(days), length) @ np.asarray(deltas)
        out["intervals"][length] = {
            a: np.quantile(draws[:, i], [0.025, 0.975]).tolist()
            for i, a in enumerate("SW")
        }
    return out


def qualifies(z):
    return all(
        item["C"]["captured"] > item[a]["captured"]
        and (tag != "all" or all(v[a][0] > 0 for v in item["intervals"].values()))
        for tag in ("all", "recent")
        for item in z[tag].values()
        for a in "SW"
    )
