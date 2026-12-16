"""Evaluate newly available reporting between the two official forecast clocks."""

from collections import Counter
from datetime import date, datetime
from itertools import pairwise

from src.analysis.six_month.contracts import add_months

from . import city_resale_firstdip as base
from . import city_resale_openingedge as edge
from .city_resale_opening import audit, compare
from .city_resale_opening_source import BY_CITY, CODES, MONTHS, ZONE
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def snapshot(r, w):
    if (
        r["origin"] != w["origin"][:7]
        or r.get("issued_on", w["origin"]) != w["issued_on"]
        or datetime.fromisoformat(r["date"]).astimezone(ZONE).date()
        >= date.fromisoformat(w["issued_on"])
        or r["data"].keys() != set(CODES.values())
    ):
        raise ValueError("unavailable vintage")
    plans = {}
    for k in r["data"]:
        pair = edge.observations(r, k, r["origin"], w["reference_month"])
        bounds = edge.bounds(*pair)
        weekly = compare(*pair)
        plans[k] = {
            "edge": bool(bounds and bounds["edge"]),
            "certain": bool(bounds and bounds["certain"]),
            "week": edge.enabled(weekly),
            "complete": weekly is not None,
        }
    return plans


def decide(original, prior, q):
    dip = "P" in original["actions"]
    flags = q["edge"], "P" in prior["actions"], q["week"], q["certain"]
    if flags[1] and not dip or flags[2] and not flags[3]:
        raise ValueError("inconsistent evidence")
    return {
        "actions": "".join(a for a, f in zip("PBCD", flags, strict=True) if dip and f),
        "complete": q["complete"],
        "h": q["edge"],
        "e": q["week"],
    }


def replay(g, cal, lag, book, parent):
    if set(book) != set(MONTHS):
        raise ValueError("missing release")
    tape, donors = base.replay(g, cal, lag)
    out, series = [], {}
    for w in tape:
        t = w["origin"]
        plans = {}
        if t[:7] in book:
            plans = series[t] = snapshot(book[t[:7]], w)
        trial = {}
        for key in ("rows", "control"):
            batch = trial[key] = {}
            if not plans:
                continue
            for k, orig in w[key].items():
                prior = parent[key][t][k]
                r = batch[k] = decide(orig, prior, plans[BY_CITY[k]])
                if lag == 2 and ("P" in r["actions"]) != ("B" in r["actions"]):
                    raise ValueError("initial changed")
        cells = {k: apply(c, trial["rows"].get(k)) for k, c in w["cities"].items()}
        out.append({**{x: w[x] for x in CLOCK}, **trial, "cities": cells})
    return out, donors, series


def report(tape, keys, cal, control):
    q = audit(tape, keys, cal, control)
    support = q["support"]
    support["edge"] = support.pop("pressure")
    support["week"] = support.pop("ease")
    for tag in ("excluded", "no_beijing"):
        seq = [
            w
            for w in tape
            if tag != "excluded" or w["reference_month"] not in ("2022-05", "2022-11")
        ]
        cities = keys - {"北京"} if tag == "no_beijing" else keys
        q[tag] = base.audit(seq, cities, cal, control)["parts"]["all"]["P"]
    return q


def changes(initial, later):
    totals = Counter()
    for t, u in pairwise(MONTHS):
        ref = str(add_months(date.fromisoformat(t + "-01"), -1))[:7]
        for k in CODES.values():
            a, b, c = [
                edge.observations(s, k, t, ref)
                for s in (initial[t], later[t], initial[u])
            ]
            x, y, z = [compare(*pair) for pair in (a, b, c)]
            before, now, after = map(edge.enabled, (x, y, z))
            totals.update(
                n=1,
                filled=int(not x and bool(z)),
                early_fill=int(not x and bool(y and z)),
                delayed_signal=int(not before and after),
                early_signal=int(not before and now and after),
                added=int(not before and now),
                removed=int(before and not now),
                both=int(bool(x and y)),
                revised=int(bool(x and y) and a != b),
                complete=int(bool(y)),
                lost=int(bool(x) and not y),
            )
            for name, (old, week) in (("initial", a), ("revision", b), ("later", c)):
                totals[name + "_month"] += int(any("-" in d for d in old))
                totals[name + "_week"] += int(any("-" in d for d in week))
    return totals
