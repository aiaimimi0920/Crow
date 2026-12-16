"""Separate national timing limits from within-month discrimination of rebounds."""

from collections import defaultdict
from datetime import date
from itertools import groupby
from math import prod

from . import city_resale_preference as pref
from . import city_resale_rolloff as trend
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_ceiling import band
from .city_resale_centres import ROSTER
from .city_resale_intent import previous
from .city_resale_netflat import certain
from .city_reversal_metrics import paired

ARMS = "NBDFLV"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def leader(scores):
    if not scores:
        return None
    peak = max(scores.values())
    top = [k for k, v in scores.items() if v == peak]
    return top[0] if len(top) == 1 else None


def replay(windows, clock, book, ids, train):
    _, (pair, _, _) = book
    out = []
    for w in pref.replay(windows, clock, book, ids, train):
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        scores = {}
        for k, c in w["cities"].items():
            seq = prices(pair[0], m, k, 3, info["issued_on"])
            if c["forecast_sign"]["D"] < 0 and certain(seq) < 0:
                scores[k] = prod(seq)
        top = leader({k: v for k, v in scores.items() if k in ROSTER})
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            d = f["D"]
            p = dict.fromkeys(ARMS, d)
            p.update(N=f["N"], F=f["B"], V=f["V"])
            if k == top:
                p.update(B=f["V"], L=-d / 2)
            cells[k] = {**project(c, p), "strength": scores.get(k)}
        out.append({"origin": t, "cities": cells})
    return out


def prefix(items):
    net = best = 0
    for _, ties in groupby(sorted(items, reverse=True), key=lambda v: v[0]):
        net += sum(y for _, y in ties)
        best = max(net, best)
    return best


def bounds(entries):
    months = defaultdict(list)
    quarters = defaultdict(int)
    for t, score, y in entries:
        months[t].append((score, y))
        quarters[previous(t)] += y
    by_month = {t: sum(y for _, y in vs) for t, vs in months.items()}
    return {
        "n": len(entries),
        "months": len(months),
        "quarter": sum(max(v, 0) for v in quarters.values()),
        "month": sum(max(v, 0) for v in by_month.values()),
        "positive": {t: v for t, v in by_month.items() if v > 0},
        "prefix": sum(prefix(vs) for vs in months.values()),
        "city": sum(y > 0 for _, _, y in entries),
    }


def ceilings(candidates):
    result = {}
    for label, start in (
        ("all", "2013-05"),
        ("post", "2022-01"),
        ("latest", "2025-01"),
    ):
        for cities in ("roster", "any"):
            for kind in ("any", "available", "added"):
                result[f"{label}/{cities}/{kind}"] = bounds(
                    [
                        (t, score, y)
                        for t, k, score, y, mode in candidates
                        if t >= start
                        and (cities == "any" or k in ROSTER)
                        and (
                            kind == "any"
                            or (mode > 0 if kind == "available" else mode == 2)
                        )
                    ]
                )
    return result


def audit(rows):
    by = defaultdict(list)
    candidates = []
    events = []
    last = {}
    for i, w in enumerate(rows):
        t = w["origin"]
        if t < "2013-05-01":
            continue
        cs = w["cities"]
        for name in trend.periods(t):
            by[name].extend(cs.values())
        for k, c in cs.items():
            by[band(c)].append(c)
            if c["strength"] is not None:
                mode = 0 if not c["signal"] else 1 if c["poll"] else 2
                candidates.append([t, k, c["strength"], c["observed_sign"], mode])
            p = c["forecast_sign"]
            if p["B"] != p["D"]:
                events.append([t, k, c["observed_sign"]])
                if k not in last or i - last[k] >= 6:
                    last[k] = i
                    by["spaced"].append(c)
    return {
        "upper_only": ceilings(candidates),
        "candidates": candidates,
        "events": events,
        "slices": {
            tag: {a: paired(cs, a, "N") for a in ARMS[1:]} for tag, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    trend.extra_checks(stats, transfer, checks)
    g = stats["joint"]["all"]
    for a in "FLV":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    z = g["audit"]["slices"].get("spaced")
    checks["spaced"] = bool(z and z["B"]["net"] > z["D"]["net"])
    for name, b in {**stats, **transfer}.items():
        checks[name + "_recent_vs_D"] = b["recent"]["pairs"]["B-D"]["net"] > 0
    return {}
