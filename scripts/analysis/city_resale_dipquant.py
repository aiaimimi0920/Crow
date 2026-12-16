"""Does the smallest negative print reveal a false first-down signal?"""

from datetime import date
from math import fsum
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_streakjoint import calls
from .city_resale_volpresence import pressure, qualifies
from .city_resale_whmix import month

BINS = ("deep", "two", "one", "flat", "up")


def actions(ticks, market):
    if ticks[-1] != 999:
        return "B" if ticks[-1] == 998 else ""
    return (
        "P"
        + ("C" if min(ticks[:2]) > 1000 else "")
        + ("D" if market and market[1] >= market[0] else "")
    )


def signal(cal, m, day, city, donors):
    prev = [add_months(m, i) for i in (-2, -1, 0)]
    if city in donors or any(str(cal[d][0]) > day for d in prev):
        raise ValueError("invalid signal panel")
    ticks = [cal[d][1][city] for d in prev]
    market = None
    if all(donors <= cal[d][1].keys() for d in prev[1:]):
        market = [sum(cal[d][1][k] > 1000 for k in donors) for d in prev[1:]]
    return {
        "ticks": ticks,
        "market": market,
        "actions": actions(ticks, market),
        "bin": BINS[min(4, max(0, ticks[-1] - 997))],
    }


def counts(rows):
    return {
        "n": len(rows),
        "net": sum(r["net"] for r in rows),
        "adverse": sum(r["adverse"] for r in rows),
    }


def matched(rows):
    deep = [r for r in rows if r["ticks"][-1] < 999]
    pairs = {"same": [], "past": []}
    for r in rows:
        if "P" not in r["actions"]:
            continue
        same = [
            x for x in deep if x["group"] == r["group"] and x["origin"] == r["origin"]
        ]
        past = max(
            (
                x
                for x in deep
                if x["city"] == r["city"] and x["origin"][:7] <= month(r["origin"], -6)
            ),
            key=lambda x: x["origin"],
            default=None,
        )
        for tag, group in (("same", same), ("past", [past] if past else [])):
            if group:
                pairs[tag].append(
                    [
                        r["origin"],
                        r["city"],
                        r["net"],
                        mean(x["net"] for x in group),
                        len(group),
                    ]
                )
    return {
        k: {
            "pairs": v,
            "n": len(v),
            "own": sum(x[2] for x in v),
            "other": fsum(x[3] for x in v),
        }
        for k, v in pairs.items()
    }


def describe(rows, last):
    selected = [r for r in rows if "P" in r["actions"]]
    return {
        "audit": {a: pressure(rows, a, last) for a in "PBCD"},
        "bins": {k: counts([r for r in rows if r["bin"] == k]) for k in BINS},
        "matched": matched(rows),
        "fresh": counts([r for r in selected if not r["prior"]]),
        "outside": counts(
            [
                r
                for r in selected
                if r["city"] not in ("北京", "成都", "南昌")
                and r["origin"][:4] != "2019"
                and r["origin"] < last
            ]
        ),
        "without_2014": counts([r for r in selected if r["origin"][:4] != "2014"]),
        "phases": [
            counts([r for r in selected if (int(r["origin"][5:7]) - 1) % 6 == i])
            for i in range(6)
        ],
        "loss": {
            a: fsum(abs(r["actual"] - c * r["forecast"]) for r in selected)
            for a, c in (("keep", 1), ("half", 0.5), ("flip", -0.5), ("full", -1))
        },
        "perturb": {
            str(x): sum(
                "P" in actions([*r["ticks"][:2], x], r["market"]) for r in selected
            )
            for x in (998, 1000)
        },
    }


def study(g, stage, cal, old, parent):
    tape = calls(g, old, stage, cal)
    forecasts = {t: cells for t, _, cells in tape}
    moves = {}
    for key in GROUPS:
        donors = set(g["groups"]["market16" if key == "other48" else "other48"])
        for r in parent[key]["ledger"]:
            m = date.fromisoformat(r["month"] + "-01")
            moves[r["origin"], r["city"]] = signal(
                cal, m, r["issued"], r["city"], donors
            )
    targets = labels(g["windows"], cal)
    out = {"checks": {"independent": False}}
    pooled = []
    for key in GROUPS:
        ref = parent[key]
        rows = []
        for r in ref["ledger"]:
            t, k = r["origin"], r["city"]
            f = forecasts[t][k]["R"]
            y = targets[t, k][0]
            if f >= 0 or abs(abs(y + f / 2) - abs(y - f) - r["delta"]) > 1e-10:
                raise ValueError("mismatched parent")
            row = {
                j: r[j]
                for j in (
                    "origin",
                    "city",
                    "issued",
                    "month",
                    "prior",
                    "adverse",
                    "net",
                    "h",
                    "delta",
                )
            }
            rows.append(
                {**row, **moves[t, k], "group": key, "forecast": f, "actual": y}
            )
        pooled.extend(rows)
        z = out[key] = describe(rows, tape[-5][0])
        z["ledger"] = rows
        for tag, i in (("all", 0 if key == "primary" else 19), ("recent", -70)):
            subset = [r for r in rows if r["origin"] >= tape[i][0]]
            r = z[tag] = evaluate(tape[i:], g["groups"][key], targets, subset)
            if any(r["scores"][a] != ref[tag]["scores"][a] for a in "JAR"):
                raise ValueError("changed reference scores")
        loss = z["loss"]
        out["checks"][key] = (
            qualifies(z, "P")
            and all(z[k]["net"] > 0 for k in ("fresh", "outside", "without_2014"))
            and loss["flip"] <= loss["half"]
        )
    out["pooled"] = describe(pooled, tape[-5][0])
    return out


def replay(panel, old, cal, parent):
    out = {s: study(g, s, cal, old[s], parent[s]) for s, g in panel.items()}
    for key in (*GROUPS, "pooled"):
        seen = {}
        for s, z in out.items():
            rows = [
                r
                for k in GROUPS
                if key in (k, "pooled")
                for r in z[k]["ledger"]
                if "P" in r["actions"]
            ]
            seen[s] = {(r["city"], r["origin"]): r for r in rows}
        a, b = seen["initial"], seen["revision"]
        if any(a[k]["net"] != b[k]["net"] for k in a.keys() & b.keys()):
            raise ValueError("same target changed")
        for z in out.values():
            z[key]["editions"] = {
                "initial_only": counts([a[k] for k in a.keys() - b.keys()]),
                "revision_only": counts([b[k] for k in b.keys() - a.keys()]),
                "both": counts([a[k] for k in a.keys() & b.keys()]),
            }
    return out
