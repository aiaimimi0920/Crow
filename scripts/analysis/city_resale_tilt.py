"""Preserve the baseline market call; apply only the incremental near-term spread."""

from collections import defaultdict
from math import expm1, fsum, log1p

from . import city_resale_horizons as monthly
from .city_direction import direction
from .city_direction_metrics import error
from .city_fold_harness import project
from .city_reversal_metrics import paired

ARMS = "NBDQSRHLVM"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in "DQSRHMV")


def combine(n, delta):
    if not direction(n) or delta == 0:
        return n
    revised = 100 * expm1(log1p(n / 100) + delta / 100)
    return revised if direction(revised) else n


def adjust(n, prior, spread, avg):
    p = dict.fromkeys(ARMS, n)
    p["D"] = prior
    if not direction(n) or spread is None:
        return p, None
    v = fsum(spread[:3])
    w = fsum(spread[3:])
    for key, delta in zip("BQSRM", (v, w, v + w, -v, avg), strict=True):
        p[key] = combine(n, delta)
    flip = direction(n) != direction(p["B"])
    if flip:
        p["L"] = -n / 2
    else:
        p["H"] = p["B"]
    unanimous = all(direction(d) * direction(n) < 0 for d in spread[:3])
    if unanimous:
        p["V"] = p["B"]
    return p, {"flip": flip, "unanimous": unanimous}


def replay(windows, clock, book, ids, train):
    rows = monthly.replay(windows, clock, book, ids, train)
    for w in rows:
        spreads = {}
        for k, c in w["cities"].items():
            d = c["monthly"]
            if d is not None:
                spreads[k] = d["B"] - d["F"]
        if spreads and spreads.keys() != w["cities"].keys():
            raise ValueError("partial monthly fit")
        avg = (
            fsum(fsum(v[:3]) for v in spreads.values()) / len(spreads)
            if spreads
            else None
        )
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p, detail = adjust(f["N"], f["B"], spreads.get(k), avg)
            w["cities"][k] = {**project(c, p), "tilt": detail}
    return rows


def audit(rows):
    by = defaultdict(list)
    for w in rows:
        for c in w["cities"].values():
            d = c.get("tilt")
            if d is None:
                continue
            tag = "flip" if d["flip"] else "stay"
            by[tag].append(c)
            by[tag + ("_all" if d["unanimous"] else "_mixed")].append(c)
            if d["flip"]:
                by["from_" + str(c["forecast_sign"]["N"])].append(c)
    return {
        tag: {
            **paired(cs, "B", "N"),
            "sum_error_delta": fsum(error(c, "B") - error(c, "N") for c in cs),
        }
        for tag, cs in by.items()
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "QSRM":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    checks["error_blocks"] = all(
        q["B-N"]["mae_delta_pp"][1] <= 0 for q in g["intervals"].values()
    )
    return {}
