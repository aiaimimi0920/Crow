"""Price-only, two-sided record reversals after an exceptional price year."""

from datetime import date
from math import prod
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_crest import YEAR
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def flags(data):
    turn = data[-1] < 0 < data[-2]
    record = data[-1] < min(0, min(data[:-1]))
    return turn and record, record, turn


def decide(ticks, market, limit, side):
    if not side or side * (prod(ticks[:-1]) - YEAR) <= limit:
        return None
    local = [side * (2 * v - j) for v, j in zip(ticks, market, strict=True)]
    raw = [side * (v - 1000) for v in ticks]
    choices = (*flags(local), flags(raw)[0])
    return {
        "actions": "".join(a for a, ok in zip("PBCD", choices, strict=True) if ok),
        "side": side,
        "gap": local[-2:],
        "floor": min(local[:-1]),
    }


def scan(g, m, at, cal, calls):
    if m < date(2014, 1, 1):
        return {}
    months = [add_months(m, i) for i in range(-12, 1)]
    if any(str(cal[q][0]) > at for q in months):
        raise ValueError("unpublished price")
    groups = g["groups"]
    data = {k: [cal[q][1][k] for q in months] for k in calls}
    rows = {}
    for name, other in (("joint", "market16"), ("market16", "joint")):
        peers = [data[k] for k in groups[other]]
        market = [int(2 * median(v)) for v in zip(*peers, strict=True)]
        changes = sorted(abs(prod(r[:-1]) - YEAR) for r in peers)
        # Exact doubled median: the annual changes exceed double precision.
        mid = len(changes) // 2
        limit = changes[mid - 1] + changes[mid]
        for k in groups[name]:
            r = decide(data[k], market, limit, direction(calls[k]))
            if r:
                rows[k] = r
    return rows


def replay(g, stage, cal):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        calls = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
        rows = scan(g, m, w["issued_on"], cal, calls)
        cells = {}
        for k, c in w["cities"].items():
            info = rows.get(k)
            cells[k] = apply(c, info if info and info["actions"] else None)
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows})
    return tape


def audit(z, prior):
    if sum(map(len, prior.values())) != 23:
        raise ValueError("wrong policy scope")
    excluded = {
        str(add_months(date.fromisoformat(t).replace(day=1), i))[:7]
        for t in prior
        for i in range(-5, 6)
    }
    z["policy_pair"] = {
        t: {k: z["rows"].get(t, {}).get(k, {}).get("actions") for k in group}
        for t, group in prior.items()
    }
    for key, v in z["signal"].items():
        ledger = z["audit"][key]["ledger"]

        def stats(rows):
            return {
                "n": len(rows),
                "net": sum(r["net"] for r in rows),
                "delta": sum(r["delta"] for r in rows),
            }

        rows = [r for r in ledger if "P" in r["actions"]]
        v["up"] = stats([r for r in rows if r["side"] == 1])
        v["down"] = stats([r for r in rows if r["side"] == -1])
        clean = v["apart"] = stats([r for r in rows if r["origin"][:7] not in excluded])
        z["checks"]["apart_" + key] = clean["net"] > 0 and clean["delta"] <= 0
