"""Compare live and fitted support using actual leave-one-out denominators."""

from collections import defaultdict
from datetime import date

from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathquota import folds
from .city_resale_pathrisk import ready
from .city_resale_pathsplit import error
from .city_resale_votetwin import CLOCK


def zone(n, v, low, high):
    if (n - 1) * v < n * (low - 1):
        return "low"
    if (n - 1) * v > n * (high - 1):
        return "high"
    return "in"


def classify(n, v, values):
    counts = [u for u in values if u >= 2]
    if len(values) < 36:
        return "early"
    if not v:
        return "alone"
    if len(counts) < 12:
        return "short"
    return zone(n, v, min(counts), max(counts))


def replay(g, cal, lag, forecasts):
    seq = g["windows"]
    plans = folds(g["groups"])
    archive = defaultdict(list)
    tape = []
    cursor = 20
    for i, (w, ref) in enumerate(zip(seq, forecasts, strict=True)):
        days = history(cal, w, lag)
        at = date.fromisoformat(w["issued_on"])
        if w["origin"] != ref["origin"]:
            raise ValueError("unmatched month")
        while cursor < i and ready(seq[cursor], days[-1], at, cal):
            cursor += 1
        if ref["last"] != (cursor - 1 if cursor > 20 else None):
            raise ValueError("changed maturity")
        states = {}
        limits = {}
        if i >= 19:
            up = {k for k, c in w["cities"].items() if c["forecast_sign"]["A"] == 1}
            for name, (ids, pool) in plans.items():
                peers = sorted(up & pool)
                values = archive[name][max(20, cursor - 36) - 20 : cursor - 20]
                zone_id = classify(len(pool), len(peers), values)
                if i >= 20:
                    archive[name].append(len(peers))
                valid = [v for v in values if v >= 2]
                limits[name] = {
                    "v": len(peers),
                    "low": min(valid, default=None),
                    "high": max(valid, default=None),
                    "months": len(valid),
                    "n": len(pool),
                    "state": zone_id,
                    "peers": peers,
                }
                for k in up.intersection(ids):
                    states[k] = name
        cells = {}
        for k, c in w["cities"].items():
            info = None
            r = ref["rows"].get(k)
            if k in states:
                name = states[k]
                context = limits[name]
                state = context["state"]
                if r:
                    if (
                        r["fold"] != name
                        or ref["fits"][name]["months"] != context["months"]
                    ):
                        raise ValueError("changed training sample")
                    if "P" in r["actions"]:
                        flags = {"in": "PBCD", "low": "CD", "high": "BD"}[state]
                        info = {"actions": flags, "state": state}
                if bool(r) != (state in ("low", "high", "in")):
                    raise ValueError("different coverage")
            elif r:
                raise ValueError("unexpected forecast")
            cells[k] = apply(c, info)
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": cells,
                "states": states,
                "limits": limits,
            }
        )
    return tape


def summarize(tape, forecasts, keys):
    stats = {}
    for state in ("early", "alone", "short", "low", "in", "high"):
        stats[state] = {"n": 0, "wrong": 0, "changed": 0, "net": 0, "q": 0.0, "P": 0.0}
    for w, f in zip(tape, forecasts, strict=True):
        for k in keys:
            if k not in w["states"]:
                continue
            c = w["cities"][k]
            d = w["limits"][w["states"][k]]
            row = stats[d["state"]]
            fall = c["observed_sign"] < 0
            row["n"] += 1
            row["wrong"] += fall
            if c["event"]:
                row["changed"] += 1
                row["net"] -= c["observed_sign"]
            if k in f["rows"]:
                scores = f["rows"][k]["scores"]
                split = (
                    sum(
                        (w["cities"][j]["observed_sign"] < 0) != fall
                        for j in d["peers"]
                    )
                    / d["v"]
                )
                row["q"] += error(scores["q"], split)
                row["P"] += error(scores["P"], int(fall))
    for state, r in stats.items():
        for a in ("q", "P"):
            r[a] = r[a] / r["n"] if r["n"] and state in ("low", "in", "high") else None
    return stats
