"""Study local breakouts that the final call still rejects."""

from collections import defaultdict
from datetime import date
from math import prod

from . import city_resale_swing as swing
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired

ARMS = "NBDVARLFMX"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in "DVARLFM")


def breakout(xs, s):
    move, pivots = swing.turns(xs)
    if not s or move != s or len(pivots) < 2:
        return {}

    def beyond(i, j, robust=False):
        return (
            s * (prod(2 * x - (s if robust else 0) for x in xs[i:j]) - 2000 ** (j - i))
            > 0
        )

    leg, near = pivots[-1], pivots[-2]
    d = beyond(near, len(xs))
    v = len(pivots) >= 3 and beyond(pivots[-3], leg)
    b = d and v
    return {
        "D": d,
        "V": v,
        "B": b,
        "A": b and s * (xs[-1] - 1000) > 0,
        "R": b and beyond(near, len(xs), True) and beyond(pivots[-3], leg, True),
        "F": b and not beyond(near, len(xs) - 1),
    }


def check(s, peers):
    return 2 * sum(s * q > 0 for q in peers) > len(peers)


def prior(value, ticks, peers):
    side = direction(value)
    shape = swing.structure(ticks[-24:], side)
    if shape and shape["flags"]["B"] and check(-side, peers):
        return -value / 2
    return value


def replay(windows, clock, book, ids, train):
    own, market, simple = book
    out = []
    for w in windows:
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        count = min(25, 1 + (m.year - min(own).year) * 12 + m.month - min(own).month)
        cells = {}
        peers = (
            [prod(prices(market, m, j, 6, at)) - 10**18 for j in market[m]["ticks"]]
            if count >= 24
            else []
        )

        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            s = -direction(n)
            ticks = prices(own, m, k, count, at) if count >= 24 else []
            flags = breakout(ticks[-24:], s)
            flags["M"] = flags.get("B", False) and check(s, peers)
            flags["L"] = count == 25 and breakout(ticks[:-1], s).get("B", False)
            p = dict.fromkeys(ARMS, n)
            for a, v in flags.items():
                if v:
                    p[a] = -n / 2

            p["X"] = prior(n, ticks, peers)
            if p["B"] != n and p["X"] != n:
                raise ValueError("unexpected overlap")
            other = simple[t][k]["forecast_pct"]["N"] if simple else n
            override = prior(other, ticks, peers)
            cells[k] = {**project(c, p), "simple": other, "override": override}
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    by = defaultdict(list)
    overlap = defaultdict(list)
    changes = []
    for w in rows:
        t = w["origin"][:7]
        for k, c in w["cities"].items():
            if "simple" not in c:
                continue
            f = c["forecast_sign"]
            if f["B"] != f["N"]:
                by[t[:4]].append(c)
                by[k].append(c)
                by["first" if f["F"] != f["N"] else "later"].append(c)
                changes.append([t, k, f["N"], c["observed_sign"]])
            if c["override"] != c["simple"]:
                state = (
                    "flat"
                    if not f["N"]
                    else "adopted"
                    if f["N"] == direction(c["override"])
                    else "rejected"
                )
                overlap[state].append(
                    project(c, {"P": c["override"], "S": c["simple"]})
                )
    return {
        "cuts": {k: paired(cs, "B", "N") for k, cs in by.items()},
        "overlap": {k: paired(cs, "P", "S") for k, cs in overlap.items()},
        "changes": changes,
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "VARLFM":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    for name, year in [("city", False), ("year", True)]:
        vals = [
            z["net"]
            for k, z in g["audit"]["cuts"].items()
            if k not in ("first", "later") and k.isdigit() == year
        ]
        checks["omit_" + name] = g["pairs"]["B-N"]["net"] > max(vals, default=0)
    return {}
