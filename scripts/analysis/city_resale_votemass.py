"""Aggregate signed city forecasts with fixed alternate voter pools."""

from datetime import date
from math import fsum

from .city_direction import direction
from .city_resale_rallyguard import strength

ARMS = "PJXYCQUGDHVWrft"
SOURCES = ("replication", "fresh", "wide")


def support(values, sign):
    if len(values) < 2:
        raise ValueError("not enough peers")
    v = [x * sign for x in values]
    n = len(v)
    total = fsum(v)
    return (
        2 * sum(direction(x) > 0 for x in v) > n,
        direction(total / n) > 0,
        direction((total - max(v)) / (n - 1)) > 0,
    )


def ballot(index, keys, target):
    cohort = [index[k] for k in keys if k != target]
    a, b, c = support([f[0] for f in cohort], -1)
    d, e, f = support([f[1] for f in cohort], 1)
    return {
        "count": a and d,
        "mean": b and e,
        "robust": c and f,
        "full_mean": b and d,
        "simple_mean": a and e,
    }


def decide(index, base, groups, k):
    whole = ballot(index, groups["joint"], k)
    donors = ballot(index, groups["donors"], k)
    parts = [ballot(index, groups[tag], k) for tag in SOURCES]
    j, p = whole["count"], whole["mean"]
    return {
        "P": p,
        "J": j,
        "X": whole["full_mean"],
        "Y": whole["simple_mean"],
        "C": whole["robust"],
        "Q": p and j,
        "U": p or j,
        "G": ballot(base, groups["joint"], k)["mean"],
        "D": donors["count"],
        "H": donors["mean"],
        "V": sum(v["count"] for v in parts) >= 2,
        "W": sum(v["mean"] for v in parts) >= 2,
        **{a: v["count"] for a, v in zip("rft", parts, strict=True)},
    }


def annual(pairs, w):
    m = date.fromisoformat(w["reference_month"] + "-01")
    out = {}
    for pair in pairs:
        a, b = [cal[m] for cal in pair]
        if max(a["public_by_day"], b["public_by_day"]) > w["issued_on"]:
            raise ValueError("source not released")
        pts = {k: (x[1], x[1] - b["ticks"][k][1]) for k, x in a["ticks"].items()}
        for k in pts:
            c = w["cities"][k]
            if c["forecast_sign"]["L"] <= 0:
                continue
            proof = strength(pair, m, k, w["issued_on"], pts)
            if c["evidence"] and c["evidence"] != proof:
                raise ValueError("different strength")
            out[k] = proof["ready"] and not proof["up"]
    return out


def replay(g, twin, simple, pairs, groups):
    tape = []
    for i, (w, old) in enumerate(zip(g["windows"], twin, strict=True)):
        active = {}
        if i >= 19:
            light = simple[i - 19]
            if any(
                w[k] != old[k] or w[k] != light[k]
                for k in ("origin", "reference_month", "issued_on")
            ):
                raise ValueError("different voting clocks")
            active = annual(pairs, w)
            forecasts = {
                k: (
                    old["cities"][k]["forecast_pct"]["L"],
                    old["cities"][k]["forecast_pct"]["T"],
                )
                for k in groups["joint"]
            }
            base = {
                k: (
                    w["cities"][k]["forecast_pct"]["N"],
                    light["cities"][k]["forecast_pct"]["N"],
                )
                for k in groups["joint"]
            }
        cells = {}
        for k, r in w["cities"].items():
            n, l = (r["forecast_pct"][a] for a in "NL")
            flags = decide(forecasts, base, groups, k) if active.get(k) else {}
            f = {"N": n, "L": l, **{a: -l / 2 if flags.get(a) else l for a in ARMS}}
            if (
                f["J"] != r["forecast_pct"]["P"]
                or l != old["cities"][k]["forecast_pct"]["L"]
            ):
                raise ValueError("original action mismatch")
            signs = {a: direction(x) for a, x in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("coverage changed")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "eligible": bool(active.get(k)),
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "cities": cells,
            }
        )
    return tape
