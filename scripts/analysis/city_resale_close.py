"""Shift the latest late-month resale snapshot to the following forecast."""

from collections import defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_close_source import cutoff
from .city_resale_crest import apply as crest
from .city_resale_crest import market_limit
from .city_resale_pulse_source import CITIES, FIELDS
from .city_reversal_metrics import paired

# E is the union. The shared harness reserves U for the original local call.
ARMS = "NBDAEPWF"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def select(source):
    if source["fields"] != FIELDS:
        raise ValueError("unexpected area fields")
    chosen = {}
    for r in source["reports"]:
        if r["status"] != "candidate":
            continue
        limit = cutoff(r["date"])
        t = limit[:7]
        visible = max(
            r[k] for k in ("visible", "date", "linked", "issued", "created", "modified")
        )
        if visible >= limit or t in chosen or not r["rows"].keys() <= set(CITIES):
            raise ValueError("late, duplicate or wrong city")
        if r["month"] != int(r["date"][5:7]) or int(r["date"][8:]) < 12:
            raise ValueError("unexpected turnover month")
        chosen[t] = r
    return chosen


def daily(edition, k):
    row = edition.get("rows", {}).get(k)
    if row is None:
        return None
    w, a, d, b, y = row
    return (y, None) if min(w, d) > 0 and None not in (a, b, y) else None


def apply(n, ticks, limit, early, late, prior):
    z = crest(n, ticks, limit, None, late, early)
    p = crest(n, ticks, limit, None, prior, None)
    a, b = z["S"], z["B"]
    return {
        "N": n,
        "B": b,
        "D": a,
        "A": a if a == b else n,
        "E": a if a != n else b,
        "P": p["B"],
        "W": z["W"],
        "F": a if early is not None else b,
    }


def replay(windows, clock, book, ids, train):
    own, peers, early, late = book
    rows = []
    for w in windows:
        t = w["origin"][:7]
        info = clock[w["origin"]]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        prev = str(add_months(date.fromisoformat(t + "-01"), -1))[:7]
        first, second, old = early.get(t, {}), late.get(t, {}), early.get(prev, {})
        if any(r and r["visible"] >= at for r in (first, second, old)):
            raise ValueError("edition not public")
        limit = market_limit(peers, m, at) if first or second or old else None
        cells = {}
        for k, c in w["cities"].items():
            a, b, d = (daily(r, k) for r in (first, second, old))
            n = c["forecast_pct"]["N"]
            if a or b or d:
                p = apply(n, prices(own, m, k, 12, at), limit, a, b, d)
            else:
                p = dict.fromkeys(ARMS, n)
            cells[k] = {**project(c, p), "early": bool(a), "late": bool(b)}
        rows.append({"origin": w["origin"], "cities": cells})
    return rows


def audit(rows):
    by = defaultdict(list)
    months = defaultdict(list)
    for w in rows:
        t = w["origin"][:7]
        for k, c in w["cities"].items():
            f = c["forecast_sign"]
            if c.get("late"):
                by["available"].append(c)
                if not c.get("early"):
                    by["new"].append(c)
                if k != "北京":
                    by["outside"].append(c)
                if t > "2017-06":
                    by["later"].append(c)
                if f["D"] == f["N"]:
                    by["unmodified"].append(c)
            if f["E"] != f["N"]:
                group = (
                    "original_only"
                    if f["B"] == f["N"]
                    else "new_only"
                    if f["D"] == f["N"]
                    else "both"
                )
                by[group].append(c)
                months[t].append((k, group, c))
    return {
        "groups": {k: {a: paired(cs, a, "N") for a in "BDE"} for k, cs in by.items()},
        "months": {
            t: [
                {"city": k, "group": g, "net": paired([c], "E", "N")["net"]}
                for k, g, c in batch
            ]
            for t, batch in months.items()
        },
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "AEPWF":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    for name in ("outside", "later", "unmodified", "new"):
        checks[name] = g["audit"]["groups"][name]["B"]["net"] > 0
    return {}
