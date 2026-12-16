"""Separate early warning from simpler continuation of a realised price move."""

from collections import defaultdict
from datetime import date
from math import prod

from . import city_resale_shock as shock
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_demand import confirm
from .city_reversal_metrics import paired
from .run_city_buyer_funds import latest

ARMS = "NBDPQLFZHV"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def action(n, d, ticks, votes, mature):
    last = next(
        (direction(v - 1000) for v in reversed(ticks) if abs(v - 1000) >= 10), 0
    )
    q = direction(prod(ticks) - 10**9)
    opposite = q * direction(n) < 0
    local = opposite and q == last
    both = local and votes["B"] == q
    tests = {
        "B": both,
        "P": local,
        "Q": opposite and votes["B"] == q,
        "L": local and votes["L"] == q,
        "F": local and votes["F"] == q,
        "Z": local and votes["C"] == q,
        "H": both and mature,
        "V": local and q * (ticks[-1] - 1000) < 0,
    }
    return {"N": n, "D": d, **{a: -n / 2 if ok else n for a, ok in tests.items()}}


def replay(windows, clock, book, ids, train):
    rows = shock.replay(windows, clock, book, ids, train)
    own, _, reports = book
    last = {}
    for i, w in enumerate(rows):
        info = clock[w["origin"]]
        at = info["issued_on"]
        m = date.fromisoformat(info["reference_month"] + "-01")
        record = latest(reports, w["origin"], at)
        votes = confirm(record)
        for k, c in w["cities"].items():
            ticks = prices(own, m, k, 3, at)
            f = c["forecast_pct"]
            p = action(f["N"], f["B"], ticks, votes, c["risk"] is not None)
            first = False
            if p["B"] != p["N"]:
                first = i - last.get(k, -6) >= 6
                last[k] = i
            w["cities"][k] = {
                **project(c, p),
                "first": first,
                "ticks": ticks,
                "source": record["observation_month"] if record else None,
            }
    return rows


def event_score(cs):
    observed = [c["risk"] for c in cs]
    alarms = [r for r in observed if r["B"][0] < 0.5]
    return {
        "n": len(cs),
        "actual": sum(bool(r["truth"]) for r in observed),
        "alerts": len(alarms),
        "correct": sum(bool(r["truth"]) for r in alarms),
        "signed": sum(shock.side(r["B"]) == r["truth"] != 0 for r in alarms),
    }


def audit(rows):
    by = defaultdict(list)
    events = []
    for w in rows:
        t = w["origin"]
        for k, c in w["cities"].items():
            if "ticks" not in c:
                continue
            p = c["forecast_sign"]
            b = p["B"] != p["N"]
            d = p["D"] != p["N"]
            r = c["risk"]
            if r is not None:
                by["continuing" if r["R"] else "new"].append(c)
            if b or d:
                by["both" if b and d else "B_only" if b else "D_only"].append(c)
                events.append(
                    {
                        "t": t,
                        "k": k,
                        "B": b,
                        "D": d,
                        "first": c["first"],
                        "ticks": c["ticks"],
                        "report": c["source"],
                        "n": p["N"],
                        "y": c["observed_sign"],
                        "future": r["truth"] if r else None,
                        "p": r["B"].tolist() if r else None,
                    }
                )
            if c["first"]:
                by["first"].append(c)
            if t[:4] not in ("2017", "2021"):
                by["outside"].append(c)
            if b:
                by["from_" + str(p["N"])].append(c)
    return {
        "alerts": {s: event_score(by[s]) for s in ("continuing", "new")},
        "splits": {
            tag: {a: paired(by[tag], a, "N") for a in "BD"}
            for tag in (
                "both",
                "B_only",
                "D_only",
                "outside",
                "first",
                "from_1",
                "from_-1",
            )
        },
        "events": events,
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "PQLFZ":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    for tag in ("outside", "first"):
        checks[tag] = g["audit"]["splits"][tag]["B"]["net"] > 0
    return {}
