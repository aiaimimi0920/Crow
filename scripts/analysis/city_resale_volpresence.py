"""Placebo: does last year's availability identify false turns without volume signs?"""

from collections import Counter

from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_streakjoint import calls
from .city_resale_tailturn import summarize
from .city_resale_whmix import month


def history(volumes):
    last = {}
    out = {}
    for t, cities in sorted(volumes.items()):
        out[t] = last.copy()
        for k, votes in cities.items():
            if not votes:
                raise ValueError("empty source set")
            last[k] = t
    return out


def annotate(row, past, current, forecast):
    t, k = row["origin"], row["city"]
    if current.get(k, {}) != row["votes"]:
        raise ValueError("source mismatch")
    last = past.get(k)
    if last and last >= t:
        raise ValueError("future exposure")
    recent = last is not None and last[:7] >= month(t, -12)
    if k in current:
        flags = "P" if recent else "C"
    else:
        flags = "PB" if recent else "D" if last else ""
    return {
        **row,
        "last": last,
        "active": bool(current),
        "forecast": forecast,
        "actions": flags,
    }


def pairs(rows, mode):
    missing = [r for r in rows if not r["votes"]]
    result = []
    for r in rows:
        if not ("B" in r["actions"] if mode == "prior" else r["votes"]):
            continue
        if mode == "city":
            end = month(r["origin"], -6)
            peer = max(
                (
                    x
                    for x in missing
                    if x["city"] == r["city"] and x["origin"][:7] <= end
                ),
                key=lambda x: x["origin"],
                default=None,
            )
        else:
            peer = min(
                (
                    x
                    for x in missing
                    if x["origin"] == r["origin"]
                    and x["j"] == r["j"]
                    and (mode != "prior" or not x["last"])
                ),
                key=lambda x: (abs(x["forecast"] - r["forecast"]), x["city"]),
                default=None,
            )
        if peer:
            result.append(
                [
                    r["origin"],
                    r["city"],
                    peer["origin"],
                    peer["city"],
                    r["net"],
                    peer["net"],
                ]
            )
    own = sum(v[-2] for v in result)
    other = sum(v[-1] for v in result)
    return {
        "n": len(result),
        "own": own,
        "peer": other,
        "diff": own - other,
        "pairs": result,
    }


def pressure(rows, arm, last):
    selected = [r for r in rows if arm in r["actions"]]
    cities = Counter()
    months = Counter()
    for r in selected:
        cities[r["city"]] += r["net"]
        for i in range(6):
            months[month(r["origin"], -i)] += r["net"]
    q = summarize(rows, arm)
    return {
        **q,
        "drop_city": q["net"] - max([0, *cities.values()]),
        "drop_six": q["net"] - max([0, *months.values()]),
        "early": sum(r["net"] for r in selected if r["origin"] < last),
    }


def describe(rows, last):
    missing = {}
    for active, seen, key in (
        (True, True, "live_seen"),
        (True, False, "live_new"),
        (False, True, "quiet_seen"),
        (False, False, "quiet_new"),
    ):
        v = [
            r["net"]
            for r in rows
            if not r["votes"] and r["active"] == active and bool(r["last"]) == seen
        ]
        missing[key] = {"n": len(v), "net": sum(v)}
    return {"missing": missing, "audit": {a: pressure(rows, a, last) for a in "PBCD"}}


def qualifies(study, arm):
    q = study["audit"][arm]
    if (
        min(
            q[k]
            for k in (
                "adverse",
                "spaced",
                "drop_city",
                "drop_year",
                "drop_six",
                "early",
            )
        )
        <= 0
    ):
        return False
    for tag in ("all", "recent"):
        s = study[tag]["scores"]
        for base in "JR":
            if (
                s[arm]["hits"] <= s[base]["hits"]
                or s[arm]["coverage"] < s[base]["coverage"]
                or s[arm]["mae"] > s[base]["mae"]
            ):
                return False
    return True


def replay(g, stage, cal, old, parent, volumes):
    tape = calls(g, old, stage, cal)
    targets = labels(g["windows"], cal)
    past = history(volumes)
    forecasts = {t: cells for t, _, cells in tape}
    if forecasts.keys() != volumes.keys():
        raise ValueError("different calendars")
    out = {"checks": {"independent": False}}
    pooled = []
    for key in GROUPS:
        ref = parent["original"][key]
        rows = []
        for r in ref["ledger"]:
            t = r["origin"]
            rows.append(annotate(r, past[t], volumes[t], forecasts[t][r["city"]]["R"]))
        pooled.extend(rows)
        study = out[key] = describe(rows, tape[-5][0])
        study["ledger"] = rows
        study["matched"] = {m: pairs(rows, m) for m in ("month", "city", "prior")}
        for tag, i in (("all", 0 if key == "primary" else 19), ("recent", -70)):
            subset = [r for r in rows if r["origin"] >= tape[i][0]]
            z = study[tag] = evaluate(tape[i:], g["groups"][key], targets, subset)
            if any(z["scores"][a] != ref[tag]["scores"][a] for a in "JAR"):
                raise ValueError("changed reference scores")
        out["checks"][key] = all(qualifies(study, a) for a in "PB")
    out["pooled"] = describe(pooled, tape[-5][0])
    return out
