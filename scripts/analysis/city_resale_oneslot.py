"""One review slot per market: tie-aware alerts, separate hard actions."""

from collections import defaultdict
from math import fsum

import numpy as np

from .city_direction import direction
from .city_paired_study import month_counts
from .city_resale_shockproof import floor_after_shocks
from .city_resale_yearspread import changes

METHODS = "PUJB"


def shortlist(cells, members):
    ranks = {k: cells[k]["rank"] for k in members if changes(cells[k], "A")}
    if len(ranks) < 2:
        return {a: [] for a in METHODS}
    seats = {"U": sorted(ranks)}
    for a in "PJB":
        low = min(r[a] for r in ranks.values())
        seats[a] = sorted(k for k, r in ranks.items() if r[a] == low)
    return seats


def cell(c, k, seats):
    f = {a: c["forecast_pct"][a] for a in "NLJA"}
    cross, amount, last = (seats[a] == [k] for a in "PJB")
    flags = (cross and amount, cross, amount, last)
    f.update({a: f["A"] if ok else f["J"] for a, ok in zip("PBCD", flags, strict=True)})
    return {
        **c,
        "forecast_pct": f,
        "forecast_sign": {a: direction(v) for a, v in f.items()},
    }


def replay(g):
    tape = []
    for i, w in enumerate(g["windows"]):
        cells = {}
        seats = {}
        for tag in ("joint", "market16"):
            members = [k for k in g["groups"][tag] if k in w["cities"]]
            if i >= 19 and len(members) != len(g["groups"][tag]):
                raise ValueError("incomplete election")
            seats[tag] = shortlist(w["cities"], members)
            cells.update({k: cell(w["cities"][k], k, seats[tag]) for k in members})
        if cells.keys() != w["cities"].keys():
            raise ValueError("unmatched groups")
        tape.append({**w, "cities": cells, "seats": seats})
    return tape


def captures(w, tag, a):
    rows = [w["cities"][k] for k in w["seats"][tag][a]]
    if not rows:
        return 0.0, 0.0
    return (
        sum(c["observed_sign"] < 0 for c in rows) / len(rows),
        sum(c["observed_pct"] <= -1 for c in rows) / len(rows),
    )


def counts(x, n):
    down, large = map(float, x.sum(axis=0))
    return {
        "down": down,
        "large": large,
        "rate": down / n if n else None,
        "large_rate": large / n if n else None,
    }


def stress(days, delta):
    annual: dict[str, float] = defaultdict(float)
    for day, x in zip(days, delta, strict=True):
        annual[day[:4]] += x
    bands = {
        b: np.percentile(month_counts(days, b) @ delta, [2.5, 97.5]).tolist()
        for b in (12, 24)
    }
    totals = {
        "total": fsum(delta),
        "recent": fsum(delta[-70:]),
        "drop_two_years": fsum(sorted([0.0, 0.0, *annual.values()])[:-2]),
        "two_months": float(floor_after_shocks(delta[:, None])[0]),
    }
    passed = (
        min(
            totals["total"],
            totals["drop_two_years"],
            totals["two_months"],
            bands[12][0],
            bands[24][0],
        )
        > 1e-10
        and totals["recent"] >= -1e-10
    )
    return {**totals, "intervals": bands, "passed": passed}


def alerts(seq, tag):
    active = [bool(w["seats"][tag]["U"]) for w in seq]
    days = tuple(w["origin"] for w in seq)
    x = {a: np.array([captures(w, tag, a) for w in seq]) for a in METHODS}
    diffs = {a: stress(days, x["P"][:, 0] - x[a][:, 0]) for a in "UJB"}
    return {
        "months": sum(active),
        "recent_months": sum(active[-70:]),
        "all": {a: counts(v, sum(active)) for a, v in x.items()},
        "recent": {a: counts(v[-70:], sum(active[-70:])) for a, v in x.items()},
        "tests": diffs,
    }
