"""Keep first-print and next-report turnover declines distinct at each cutoff."""

from datetime import date
from itertools import combinations, pairwise
from math import comb, prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def adjacent(a, b):
    days = (date.fromisoformat(b["day"]) - date.fromisoformat(a["day"])).days
    return a["year"] == b["year"] and b["week"] == a["week"] + 1 and 4 <= days <= 10


def wave(reports, issued):
    available = [r for r in reports if "week" in r and r["by"] < issued]
    if (
        not available
        or (date.fromisoformat(issued) - date.fromisoformat(available[-1]["day"])).days
        > 14
    ):
        return None
    chain = [available[-1]]
    for r in reversed(available[-4:-1]):
        if not adjacent(r, chain[0]):
            break
        chain.insert(0, r)
    size = len(chain)

    def negative(n):
        return (
            size >= n
            and all(r["yoy"] < 0 for r in chain[-n:])
            and all(r["previous"] < 0 for r in chain[1 - n :])
        )

    flags = (negative(4), negative(2), chain[-1]["yoy"] < 0, size == 4)
    return {
        "ids": [r["id"] for r in chain],
        "actions": "".join(a for a, ok in zip("PBCD", flags, strict=True) if ok),
    }


def replay(g, stage, cal, reports):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        at = w["issued_on"]
        info = wave(reports, at)
        rows = {}
        if info:
            history_months = [add_months(m, i) for i in range(-5, 1)]
            if any(str(cal[q][0]) > at for q in history_months):
                raise ValueError("unpublished price")
            for k, c in w["cities"].items():
                if direction(c["forecast_pct"]["A"]) != 1:
                    continue
                ticks = [cal[q][1][k] for q in history_months]
                if prod(ticks[-3:]) < prod(ticks[:3]):
                    rows[k] = info
        cells = {}
        for k, c in w["cities"].items():
            row = rows.get(k)
            cells[k] = apply(c, row if row and row["actions"] else None)
        tape.append(
            {**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows, "wave": info}
        )
    return tape


def timing(pairs):
    selected = [gain for on, gain in pairs if on]
    n = len(selected)
    net = sum(selected)
    total = comb(len(pairs), n)
    at_least = sum(sum(test) >= net for test in combinations([q for _, q in pairs], n))
    return {
        "n": n,
        "net": net,
        "drop": net - max(selected, default=0),
        "total": total,
        "at_least": at_least,
    }


def audit(z, tape, policy):
    z["waves"] = {w["origin"]: w["wave"] for w in tape if w["wave"]}
    z["policy"] = {}
    for w in tape:
        t = w["origin"]
        if t in policy:
            z["policy"][t] = {
                "wave": w["wave"],
                "eligible": sorted(policy[t].keys() & w["rows"].keys()),
            }
    for key, v in z["signal"].items():
        scope = set(z["groups"][key])
        months = {}
        for w in tape:
            if not w["wave"]:
                continue
            calls = w["rows"].keys() & scope
            signs = [w["cities"][k]["observed_sign"] for k in calls]
            months[w["origin"]] = {
                "n": len(signs),
                "recover": signs.count(-1),
                "net": -sum(signs),
            }
        v["months"] = months
        v["timing"] = timing(
            [
                ("P" in w["actions"], months[t]["net"])
                for t, w in z["waves"].items()
                if "D" in w["actions"]
            ]
        )
        net = v["timing"]["net"]
        if net != z["audit"][key]["P"]["net"]:
            raise ValueError("different monthly accounting")
        z["checks"]["timing_" + key] = (
            v["timing"]["drop"] > 0 and net > z["audit"][key]["D"]["net"]
        )


def revisions(reports):
    pairs = [
        (a, b)
        for a, b in pairwise([r for r in reports if "week" in r])
        if adjacent(a, b)
    ]
    return {
        "n": len(pairs),
        "different": sum(a["yoy"] != b["previous"] for a, b in pairs),
        "changed_decline": [
            [a["id"], b["id"]]
            for a, b in pairs
            if (a["yoy"] < 0) != (b["previous"] < 0)
        ],
    }
