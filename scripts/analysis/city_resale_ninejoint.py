"""Separate concurrent turnover confirmation from subsequent price persistence."""

from collections import Counter, defaultdict
from datetime import date
from math import fsum, prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_nineturn import broad, trend
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def confirmation(issues, move):
    if len(issues) != 4 or any("skip" in r for r in issues):
        return "missing"
    if len({r["scope"] for r in issues}) != 1:
        return "missing"
    return "yes" if all(r["yoy_pct"] * move > 0 for r in issues) else "no"


def actions(state, local):
    joint = state == "yes"
    return (
        ("P" if joint and local else "")
        + ("B" if joint else "")
        + ("C" if local else "")
        + "D"
    )


def decide(forecasts, prices, pools, wave, new_home):
    if not wave or not wave["sign"]:
        return {}
    move = wave["sign"]
    if broad(prices, pools) != [-move, -move]:
        return {}
    state = confirmation([new_home[i] for i in wave["ids"]], move)
    out = {}
    for city, value in forecasts.items():
        if direction(value) != -move:
            continue
        local = (prices[city][-1] - 1000) * move > 0
        out[city] = {
            "ids": wave["ids"],
            "move": move,
            "new_home": state,
            "local": local,
            "actions": actions(state, local),
        }
    return out


def replay(g, stage, cal, reports, new_home):
    tape = []
    for w in g["windows"]:
        months = history(cal, w, 2 if stage == "initial" else 1)
        wave = trend(reports, w["issued_on"])
        calls = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
        prices = {k: [cal[m][1][k] for m in months] for k in calls}
        rows = decide(calls, prices, g["groups"], wave, new_home)
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows})
    return tape


def outcomes(r, cal):
    start = date.fromisoformat(r["origin"]).replace(day=1)
    ticks = [cal[add_months(start, j)][1][r["city"]] for j in range(1, 7)]
    return [(prod(part) - 10**9) * r["move"] > 0 for part in (ticks[:3], ticks[3:])]


def summarize(rows, cal):
    months = Counter()
    early = late = faded = 0
    for r in rows:
        months[r["origin"]] += r["net"]
        a, b = outcomes(r, cal)
        early += a
        late += b
        faded += a and not b
    return {
        "months": dict(months),
        "n": len(rows),
        "net": months.total(),
        "drop": months.total() - max(months.values(), default=0),
        "delta": fsum(r["delta"] for r in rows),
        "early": early,
        "late": late,
        "faded": faded,
    }


def audit(z, old, cal):
    expected = {
        (t, k)
        for t, cells in old["rows"].items()
        for k, r in cells.items()
        if "P" in r["actions"] or "D" in r["actions"]
    }
    if expected != {(t, k) for t, cells in z["rows"].items() for k in cells}:
        raise ValueError("unmatched turnover decisions")
    for key, result in z["signal"].items():
        ledger = z["audit"][key]["ledger"]
        for move, name in ((1, "rise"), (-1, "fall")):
            rows = [r for r in ledger if r["move"] == move]
            groups = defaultdict(list)
            for r in rows:
                groups[r["new_home"] + ("_local" if r["local"] else "_other")].append(r)
            details = result[name] = {k: summarize(v, cal) for k, v in groups.items()}
            p = summarize([r for r in rows if "P" in r["actions"]], cal)
            if p["n"] and p != details.get("yes_local"):
                raise ValueError("different joint confirmation")
            z["checks"][key + "_" + name] = (
                min(p["net"], p["drop"]) > 0 and p["delta"] <= 0
            )
