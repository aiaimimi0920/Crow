"""Evaluate the year-to-date column and the two contemporaneous reconstructions."""

from fractions import Fraction
from statistics import mean

import numpy as np

from .city_direction import direction
from .city_paired_study import month_counts
from .city_resale_flatfill import history
from .city_resale_historyfloor import limits


def estimates(rows):
    # The January month-on-month number links to last year and is not used.
    prices = [Fraction(1)]
    for x, _ in rows[1:]:
        prices.append(prices[-1] * x / 1000)
    prior = sum(p / y for p, (_, y) in zip(prices, rows, strict=True))
    return Fraction(sum(y for _, y in rows), len(rows)), sum(prices) / prior


def consistent(annual, printed):
    low = high = 0
    for i, (y, v) in enumerate(zip(annual, printed, strict=True), 1):
        low += 2 * y - 1
        high += 2 * y + 1
        if v is not None:
            low = max(low, i * (2 * v - 1))
            high = min(high, i * (2 * v + 1))
        if low > high:
            return False
    return True


def level(rows, side):
    # Each earlier price in units of today's price. For a rise use low monthly inputs.
    p = Fraction(1)
    total = p
    for x, _ in reversed(rows[1:]):
        p = p * 2000 / (2 * x - side)
        total += p
    return side * (len(rows) - total) > 0


def series(panel, m, k):
    return [panel[m.replace(month=i)][k][:2] for i in range(1, m.month + 1)]


def inspect(panels, printed):
    out = {}
    for tag, panel in panels.items():
        errors: dict[str, list] = {"A": [], "R": []}
        conflicts = []
        for m, source in printed.items():
            for k, value in source["ticks"][tag].items():
                rows = series(panel, m, k)
                a, r = estimates(rows)
                errors["A"].append(abs(a - value))
                errors["R"].append(abs(r - value))
                issued = [None] + [
                    printed[m.replace(month=i)]["ticks"][tag][k]
                    for i in range(2, m.month + 1)
                ]
                if not consistent([y for _, y in rows], issued):
                    conflicts.append([str(m)[:7], k])
        out[tag] = {
            "inconsistent_prefix": conflicts,
            **{
                a: {
                    "cells": len(e),
                    "mae_pp": float(mean(e) / 10),
                    "max_pp": float(max(e) / 10),
                    "over_half": sum(2 * t > 1 for t in e),
                    "over_one": sum(t > 1 for t in e),
                }
                for a, e in errors.items()
            },
        }
    return out


def flags(j, resale, new, official):
    if not j:
        return ""
    values = [estimates(t) for t in (resale, new)]
    a, r = zip(*values, strict=True)
    latest = (resale[-1][1], new[-1][1])

    def turns(avg):
        return all(j * (v - y) > 1 for v, y in zip(avg, latest, strict=True))

    def both(avg):
        return all((v - 1000) * j > 0 for v in avg) and turns(avg)

    q = official if official is not None else a
    own = level(resale, j)
    p = both(q)
    arms = {
        "P": p and own,
        "A": both(a) and own,
        "B": both(r) and own,
        "C": p,
        "D": p and level(resale, -j),
        "W": turns(q) and own,
    }
    return "".join(a for a, ok in arms.items() if ok)


def update(c, actions):
    f = {a: c["forecast_pct"][a] for a in "NLJ"}
    f.update({a: -f["J"] / 2 if a in actions else f["J"] for a in "PABCD"})
    signs = {a: direction(v) for a, v in f.items()}
    if len(set(map(bool, signs.values()))) != 1:
        raise ValueError("coverage changed")
    return {
        **{k: c[k] for k in ("observed_pct", "observed_sign", "rank")},
        "forecast_pct": f,
        "forecast_sign": signs,
        "flags": actions,
    }


def replay(g, cal, lag, panels, printed):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        source = printed.get(m)
        ready = m.year >= 2013 and m.month >= 3
        if ready:
            if (m.year >= 2023) != (source is not None):
                raise ValueError("missing year-to-date source")
            if any(
                str(cal[m.replace(month=i)][0]) > w["issued_on"]
                for i in range(1, m.month + 1)
            ):
                raise ValueError("future source")
        cells = {}
        for k, c in w["cities"].items():
            actions = ""
            if ready:
                official = (
                    tuple(source["ticks"][a][k] for a in ("resale", "new"))
                    if source
                    else None
                )
                actions = flags(
                    c["forecast_sign"]["J"],
                    series(panels["resale"], m, k),
                    series(panels["new"], m, k),
                    official,
                )
            cells[k] = update(c, actions)
        tape.append(
            {
                **w,
                "plans": {"ready": ready, "printed": ready and source is not None},
                "cities": cells,
            }
        )
    return tape


def audit(seq, keys):
    days = tuple(w["origin"] for w in seq)
    draws = {str(q): month_counts(days, q) for q in (12, 24)}
    rows = [[w["cities"][k] for k in keys] for w in seq]
    scope = {}
    for a in "PCW":
        mask = np.array(
            [
                [
                    a in c["flags"]
                    and c["forecast_sign"]["J"] * c["observed_sign"] == -1
                    for c in line
                ]
                for line in rows
            ]
        )
        z = limits(days, mask, draws)
        z["actions"] = sum(a in c["flags"] for line in rows for c in line)
        scope[a] = z
    subset = [w for w in seq if w["plans"]["printed"]]
    diff = []
    counts = dict.fromkeys("PABCD", 0)
    for w in subset:
        for k in keys:
            c = w["cities"][k]
            f = c["forecast_sign"]
            gain = -f["J"] * c["observed_sign"]
            for a in counts:
                counts[a] += gain * int(a in c["flags"])
            if f["P"] != f["A"]:
                diff.append([w["origin"], k, gain if "P" in c["flags"] else -gain])
    if sum(t[-1] for t in diff) != counts["P"] - counts["A"]:
        raise ValueError("unmatched change")
    return {
        "scope": scope,
        "eligible": sum(w["plans"]["ready"] for w in seq),
        "printed": len(subset),
        "net_printed": counts,
        "changed_from_A": diff,
    }


def check(z, d):
    net = z["all"]["added"]["P"]["net"]
    q = d["net_printed"]
    return q["P"] > max(q["A"], q["B"]) and all(
        net > z["all"]["added"][a]["net"] for a in "CD"
    )
