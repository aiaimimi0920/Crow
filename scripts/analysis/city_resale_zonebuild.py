"""Regional gap between published sales and investment growth, not net cash flow."""

from collections import Counter
from fractions import Fraction

import numpy as np

from .city_direction import direction
from .city_paired_study import month_counts
from .city_resale_flatfill import history
from .city_resale_historyfloor import limits
from .city_resale_zoneflow import area
from .run_city_buyer_funds import latest

ARMS = "PABCD"


def safe(x, margin=0):
    return int(x > margin) - int(x < -margin)


def vote(r, z, column=2, relative=True):
    def gap(k):
        return r["sales"][k][3] - r["investment"][k][column]

    d = gap(z)
    s = safe(d, 1)
    if s != safe(r["sales"][z][1]) or (relative and s != safe(d - gap("A"), 2)):
        return 0
    return s


def signals(r, z):
    keys = "ECWN" if "N" in r["sales"] else "ECW"
    side = safe(r["sales"][z][3])
    return {
        "P": vote(r, z),
        "A": vote(r, z, 3),
        "B": vote(r, z, relative=False),
        "C": side if side == safe(r["sales"][z][1]) else 0,
        "D": vote(r, keys[(keys.index(z) + 1) % len(keys)]),
    }


def select(j, ticks, votes):
    if not j or not votes:
        return ""
    a, b, c = ticks
    local = safe(2 * c - a - b, 2) == -j
    flags = "".join(k for k in ARMS if local and votes[k] == -j)
    if votes["P"] == -j:
        flags += "V"
    if local:
        flags += "W"
    return flags


def update(c, ticks, z, votes):
    f = {a: c["forecast_pct"][a] for a in "NLJ"}
    flags = select(direction(f["J"]), ticks, votes)
    f.update({a: -f["J"] / 2 if a in flags else f["J"] for a in ARMS})
    signs = {a: direction(v) for a, v in f.items()}
    if len(set(map(bool, signs.values()))) != 1:
        raise ValueError("coverage changed")
    return {
        **{a: c[a] for a in ("observed_pct", "observed_sign", "rank")},
        "forecast_pct": f,
        "forecast_sign": signs,
        "zone": z,
        "flags": flags,
    }


def replay(g, cal, lag, series):
    tape = []
    for i, w in enumerate(g["windows"]):
        months = history(cal, w, lag)
        r = latest(series, w["origin"], w["issued_on"]) if i >= 19 else None
        sales = r["sales"] if r and r["investment"] else None
        votes = {z: signals(r, z) for z in sales if z != "A"} if sales else {}
        cells = {}
        for k, c in w["cities"].items():
            z = area(k, sales) if sales else None
            cells[k] = update(c, [cal[m][1][k] for m in months], z, votes.get(z))
        info = {"report": r["observation_month"] if r else None, "votes": votes}
        tape.append({**w, "plans": info, "cities": cells})
    return tape


def audit(seq, members):
    days = tuple(w["origin"] for w in seq)
    draws = {str(q): month_counts(days, q) for q in (12, 24)}
    rows = [[w["cities"][k] for k in members] for w in seq]
    region: Counter[str] = Counter()
    release: Counter[str] = Counter()
    expected = Fraction(0)
    for w, line in zip(seq, rows, strict=True):
        for j in (-1, 1):
            pool = [
                c for c in line if "W" in c["flags"] and c["forecast_sign"]["J"] == j
            ]
            if not pool:
                continue
            chosen = [c for c in pool if "P" in c["flags"]]
            expected += Fraction(
                -j * sum(c["observed_sign"] for c in pool) * len(chosen), len(pool)
            )
            for c in chosen:
                gain = -j * c["observed_sign"]
                region[c["zone"]] += gain
                release[w["plans"]["report"]] += gain
    scope = {}
    for a in ARMS + "VW":
        mask = np.asarray(
            [
                [
                    a in c["flags"]
                    and c["observed_sign"] * c["forecast_sign"]["J"] == -1
                    for c in line
                ]
                for line in rows
            ]
        )
        z = limits(days, mask, draws)
        z["actions"] = sum(a in c["flags"] for line in rows for c in line)
        scope[a] = z
    return {
        "scope": scope,
        "months": sum(bool(w["plans"]["votes"]) for w in seq),
        "by_region": dict(region),
        "by_report": dict(release),
        "expected": str(expected),
        "drop_best": sum(release.values()) - max([0, *release.values()]),
    }


def extra(z, d):
    net = z["all"]["added"]["P"]["net"]
    if net != sum(d["by_report"].values()):
        raise ValueError("inconsistent attribution")
    return (
        net > Fraction(d["expected"])
        and d["drop_best"] > 0
        and all(net > z["all"]["added"][a]["net"] for a in "ABCD")
    )
