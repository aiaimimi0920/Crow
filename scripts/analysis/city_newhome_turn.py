"""Predeclared price turns and within-month selection checks on market dissents."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_deed_peers import selections
from .city_direction import direction

ARMS = "NBDAQRHXT"


def signal(cal: dict, m: date, city: str, day: str, d: int) -> dict:
    months = [add_months(m, -j) for j in range(7)]
    if months[-1] < min(cal):
        return {}
    rows = [cal[t] for t in months]
    if any(w["public_by_day"] > day for w in rows):
        raise ValueError("unpublished price signal")
    a, b, c = (rows[i]["ticks"][city][1] for i in (0, 3, 6))
    delta, change = d * (a - b), d * (a - 2 * b + c)
    worst = prod(2 * r["ticks"][city][0] - d for r in rows[:3])
    return {"delta": delta, "change": change, "quarter": d * (worst - 2000**3)}


def turns(f: dict) -> bool:
    return bool(f) and f["delta"] > 1 and f["change"] > 2 and f["quarter"] > 0


def calls(n: float, x: float, new: dict, resale: dict) -> dict:
    p = dict.fromkeys(ARMS, n)
    if not new:
        if x != n:
            raise ValueError("missing price history for tax comparison")
        return p
    flip = -n / 2
    if new["delta"] > 1:
        p["D"] = flip
        if new["change"] > 2:
            p["A"] = flip
    if new["quarter"] > 0:
        p["Q"] = flip
    p["R"] = flip if turns(resale) else n
    p["X"] = x
    if turns(new):
        p.update(B=flip, T=x, H=n / 2)
    return p


def replay(rows: list, groups: dict, clock: dict, new: dict, resale: dict) -> tuple:
    out, events = [], []
    for row in rows:
        t = row["origin"]
        at = clock[t]["issued_on"]
        m = date.fromisoformat(clock[t]["reference_month"] + "-01")
        cells = row["cities"]
        balance = Counter()
        for k, c in cells.items():
            balance[groups[k]] += c["forecast_sign"]["N"]
        total = sum(balance.values())
        batch = {}
        for k, c in cells.items():
            d = direction(total - balance[groups[k]])
            n, x = (c["forecast_pct"][a] for a in "NX")
            eligible = d * direction(n) < 0
            f = signal(new, m, k, at, d) if eligible else {}
            r = signal(resale, m, k, at, d) if eligible else {}
            if bool(f) != bool(r):
                raise ValueError("different price history")
            p = calls(n, x, f, r)
            if eligible:
                events.append(
                    {
                        "origin": t,
                        "issued_on": at,
                        "city": k,
                        "major": d,
                        "new": f,
                        "resale": r,
                        "changed": [a for a in ARMS if p[a] != n],
                    }
                )
            p["U"] = c["forecast_pct"]["U"]
            batch[k] = {
                **c,
                "forecast_pct": p,
                "forecast_sign": {a: direction(v) for a, v in p.items()},
            }
        out.append({"origin": t, "cities": batch})
    return out, events


def conditional(strata: list) -> dict:
    """Exact counts for random sets with the observed size in each stratum."""
    distribution = Counter({0: 1})
    observed = chosen = variable = 0
    for units in strata:
        count = sum(take for take, hit in units)
        if not count:
            continue
        observed += sum(hit for take, hit in units if take)
        chosen += count
        ways = selections([hit for take, hit in units], count)
        variable += len(ways) > 1
        updated = Counter()
        for a, n in distribution.items():
            for b, k in ways.items():
                updated[a + b] += n * k
        distribution = updated
    weight = sum(distribution.values())
    numerator = sum(a * n for a, n in distribution.items())
    return {
        "selected": chosen,
        "informative": variable,
        "corrected": observed,
        "expected": numerator / weight,
        "above_expected": observed * weight > numerator,
        "right_tail": sum(n for a, n in distribution.items() if a >= observed) / weight,
    }


def diagnose(rows: list, events: list) -> dict:
    index = {w["origin"]: w["cities"] for w in rows}
    buckets = defaultdict(list)
    phases = [0] * 6
    tax = {}
    for e in events:
        if not e["new"]:
            continue
        t, d = e["origin"], e["major"]
        y = index[t][e["city"]]["observed_sign"]
        take = "B" in e["changed"]
        buckets[t, d].append((take, int(y == d)))
        if take:
            phases[(int(t[5:7]) - 1) % 6] += y * d
        if "X" in e["changed"]:
            item = tax.setdefault(t, {"n": 0, "selected": 0, "up": 0, "down": 0})
            item["n"] += 1
            if take:
                item["selected"] += 1
                if y:
                    item["up" if y > 0 else "down"] += y * d
    return {
        "selection": conditional(list(buckets.values())),
        "phases": phases,
        "tax": tax,
    }
