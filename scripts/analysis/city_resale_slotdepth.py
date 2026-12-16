"""Exact one-seat allocation under matched candidate counts, keeping ranks fixed."""

from fractions import Fraction
from itertools import groupby
from math import comb, fsum

import numpy as np

from .city_direction_metrics import error, hit
from .city_resale_oneslot import METHODS, shortlist, stress

POOLS = ("joint", "market16")
KINDS = ("full", "matched", "two")


def weights(values, d):
    n = len(values)
    if not 2 <= d <= n:
        raise ValueError("invalid candidate depth")
    denominator = comb(n, d)
    remaining = n
    out = {}
    for _, group in groupby(
        sorted(values, key=values.__getitem__), key=values.__getitem__
    ):
        tied = list(group)
        before = comb(remaining, d)
        remaining -= len(tied)
        # Exclude all better ranks and include at least one member of this tie.
        prob = Fraction(before - comb(remaining, d), len(tied) * denominator)
        out.update(dict.fromkeys(tied, prob))
    return out


def measure(cells, keys, d):
    if not d:
        return {a: [0.0] * 4 for a in METHODS}
    rows = {}
    for a in METHODS:
        p = weights({k: 0 if a == "U" else cells[k]["rank"][a] for k in keys}, d)
        impact = []
        for k, q in p.items():
            c = cells[k]
            if c["forecast_sign"]["J"] != 1 or c["forecast_sign"]["A"] != -1:
                raise ValueError("invalid action")
            impact.append(
                (
                    q * (c["observed_sign"] < 0),
                    q * (c["observed_pct"] <= -1),
                    q * (int(hit(c, "A")) - int(hit(c, "J"))),
                    float(q) * (error(c, "A") - error(c, "J")),
                )
            )
        rows[a] = [fsum(col) for col in zip(*impact, strict=True)]
    return rows


def month(w, groups):
    keys = {}
    for tag in POOLS:
        seats = shortlist(w["cities"], groups[tag])
        if seats != w["seats"][tag]:
            raise ValueError("inconsistent seat selection")
        keys[tag] = seats["U"]
    depth = min(map(len, keys.values()))
    out = {"origin": w["origin"], "depth": depth}
    for tag, ids in keys.items():
        counts = (len(ids), depth, 2 if depth else 0)
        out[tag] = {
            "size": len(ids),
            **{
                a: measure(w["cities"], ids, n)
                for a, n in zip(KINDS, counts, strict=True)
            },
        }
    return out


def attribution(rows):
    a, b = (rows[tag] for tag in POOLS)

    def split(pool):
        full = pool["full"]["P"][0]
        if not rows["depth"]:
            return np.array([full, 0.0, 0.0, 0.0])
        base = pool["matched"]["U"][0]
        equal = pool["matched"]["P"][0]
        return np.array([0.0, base, full - equal, equal - base])

    return split(a) - split(b)


def summary(rows, groups):
    parts = np.array([attribution(row) for row in rows]).sum(axis=0)
    out = {
        "months": sum(bool(row["depth"]) for row in rows),
        "gap": dict(
            zip(
                ("calendar", "prevalence", "depth", "ordering"),
                parts.tolist(),
                strict=True,
            )
        ),
    }
    for tag in POOLS:
        n = len(rows) * len(groups[tag])
        result = {}
        for kind in KINDS:
            stats = {}
            for arm in METHODS:
                down, large, net, loss = map(
                    float, np.array([row[tag][kind][arm] for row in rows]).sum(axis=0)
                )
                stats[arm] = {
                    "down": down,
                    "large": large,
                    "net": net,
                    "mae_delta_pp": loss / n,
                }
            result[kind] = stats
        out[tag] = result
    delta = fsum(
        row["joint"]["full"]["P"][0] - row["market16"]["full"]["P"][0] for row in rows
    )
    if abs(delta - sum(parts)) > 1e-10:
        raise ValueError("unbalanced attribution")
    return out


def diagnose(g):
    rows = [month(w, g["groups"]) for w in g["windows"][19:]]
    days = tuple(row["origin"] for row in rows)
    checks = {}
    for tag in POOLS:
        v = [row[tag]["matched"] for row in rows]
        checks[tag] = {
            a: stress(days, np.array([x["P"][0] - x[a][0] for x in v])) for a in "UJB"
        }
    gap = stress(days, np.array([attribution(row)[-1] for row in rows]))
    all_rows = summary(rows, g["groups"])
    for tag in POOLS:
        for a in METHODS:
            for k in ("down", "large"):
                if (
                    abs(all_rows[tag]["full"][a][k] - g["alerts"][tag]["all"][a][k])
                    > 1e-10
                ):
                    raise ValueError("different full pool")
    return {
        "all": all_rows,
        "recent": summary(rows[-70:], g["groups"]),
        "tests": checks,
        "ordering": gap,
        "months": rows,
    }
