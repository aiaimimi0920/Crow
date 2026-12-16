"""Separate current acceleration from a year-earlier denominator effect."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_newhome_turn import conditional, signal, turns
from .city_pmi_once import prices

ARMS = "NBDAOMKL"


def evidence(ticks: list[int], d: int) -> tuple[bool, bool]:
    """Adverse half-ticks in disjoint quarters, no rounding of products."""
    early = prod(2 * v + d for v in ticks[:3])
    late = prod(2 * v - d for v in ticks[3:])
    return (late - early) * d > 0, (late - 2000**3) * d > 0


def classify(e: dict, m: date, cal: dict) -> dict:
    city, day, d = e["city"], e["issued_on"], e["major"]
    f = signal(cal, m, city, day, d)
    if f != e["new"]:
        raise ValueError("different price signal")
    if not f:
        return {}
    speed, current = evidence(prices(cal, m, city, 6, day), d)
    base = None
    if add_months(m, -17) >= min(cal):
        old = prices(cal, add_months(m, -12), city, 6, day)
        base = all(evidence(old, -d))
    a = f["delta"] > 1 and f["change"] > 2
    confirmed = turns(f)
    if (
        a != ("A" in e["changed"])
        or confirmed != ("B" in e["changed"])
        or current != ("Q" in e["changed"])
    ):
        raise ValueError("different parent decision")
    unconfirmed = a and not current
    return {
        "A": a,
        "O": confirmed,
        "D": unconfirmed,
        "M": speed,
        "B": unconfirmed and speed,
        "K": base,
        "L": base and unconfirmed,
    }


def project(rows: list, features: dict) -> list:
    out = []
    for w in rows:
        t = w["origin"]
        cells = {}
        for k, c in w["cities"].items():
            f = features.get((t, k), {})
            n = c["forecast_pct"]["N"]
            p = {a: -n / 2 if f.get(a) else n for a in ARMS}
            p["U"] = c["forecast_pct"]["U"]
            cells[k] = {
                **c,
                "forecast_pct": p,
                "forecast_sign": {a: direction(v) for a, v in p.items()},
            }
        out.append({"origin": t, "cities": cells})
    return out


def attribution(rows: list, features: dict, common: set) -> dict:
    pools = {a: defaultdict(list) for a in ("B", "D", "within_D")}
    cross = {}
    phases = {a: [0] * 6 for a in "BD"}
    months = {}
    for w in rows:
        t = w["origin"]
        if t in common:
            months[t] = dict.fromkeys("BDKL", 0)
        for k, c in w["cities"].items():
            f = features.get((t, k))
            if not f:
                continue
            d = -c["forecast_sign"]["N"]
            y = c["observed_sign"]
            key = t, d
            gain = y * d
            if (t in common) != (f["K"] is not None):
                raise ValueError("incorrect comparison period")
            if t in common:
                for a in months[t]:
                    months[t][a] += gain if f[a] else 0
            for a in "BD":
                pools[a][key].append((f[a], int(y == d)))
                if f[a]:
                    phases[a][(int(t[5:7]) - 1) % 6] += gain
            if f["D"]:
                pools["within_D"][key].append((f["B"], int(y == d)))
                state = ("speed" if f["M"] else "no_speed") + ":" + str(f["K"])
                z = cross.setdefault(state, {"n": 0, "up": 0, "down": 0, "net": 0})
                z["n"] += 1
                z["net"] += gain
                if y:
                    z["up" if y > 0 else "down"] += gain
    return {
        "cross": cross,
        "phases": phases,
        "common": {a: sum(z[a] for z in months.values()) for a in "BDKL"},
        "months": months,
        "selection": {a: conditional(list(g.values())) for a, g in pools.items()},
    }
