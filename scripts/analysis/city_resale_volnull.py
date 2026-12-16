"""Conditional reassignment and a separate weekly test of the first-down effect."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from itertools import combinations
from math import fsum

from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_streakjoint import calls
from .city_resale_tailturn import summarize
from .city_resale_whmix import month


def weeks(reports, allowed, origins, delay):
    result = {}
    for t in origins:
        end = date.fromisoformat(t)
        start = str(end - timedelta(days=14))
        close = str(end - timedelta(days=delay))
        latest = max(
            (r for r in reports if start <= r["period"] <= r["ready"] < close),
            key=lambda r: (r["period"], r["ready"], r["code"]),
            default=None,
        )
        if not latest:
            continue
        src, code = latest["source"], latest["code"]
        votes = {
            k: v[0] > 0
            for k, v in latest["votes"].items()
            if src == "BOC" or "P" in allowed[code].get(k, "")
        }
        result[t] = {
            "code": code,
            "source": src,
            "votes": votes if len(votes) >= 5 else {},
        }
    return result


def reassign(rows, kind):
    groups = defaultdict(list)
    for r in rows:
        if "B" in r["actions"]:
            key = (
                r[kind] if kind != "sources" else (r["city"], tuple(sorted(r["votes"])))
            )
            groups[r.get("group"), key].append(r)
    hist = Counter({0: 1})
    free = 0
    for v in groups.values():
        n = sum("P" in r["actions"] for r in v)
        free += 0 < n < len(v)
        subtotal = Counter(
            sum(r["net"] for r in choice) for choice in combinations(v, n)
        )
        joint = Counter()
        for x, c in hist.items():
            for y, d in subtotal.items():
                joint[x + y] += c * d
        hist = joint
    observed = sum(r["net"] for r in rows if "P" in r["actions"])
    total = sum(hist.values())
    return {
        "free": free,
        "count": total,
        "expected": sum(x * n for x, n in hist.items()) / total,
        "at_least": sum(n for x, n in hist.items() if x >= observed),
        "distribution": sorted([x, n] for x, n in hist.items()),
    }


def recast(row, weekly, only_new):
    orig = row["votes"]
    if only_new and orig:
        return None
    votes = orig
    if weekly is not None:
        week = weekly.get(row["origin"])
        k = row["city"]
        votes = (
            {week["source"]: week["votes"][k]} if week and k in week["votes"] else {}
        )
    flags = ("PB" if all(votes.values()) else "BC") if votes else "D"
    if weekly is None and (("P" in flags) != ("D" in row["actions"])):
        raise ValueError("different fixed rule")
    return {**row, "votes": votes, "actions": flags, "parent": "D" in row["actions"]}


def audit(rows, last):
    selected = [r for r in rows if "P" in r["actions"]]
    city = Counter()
    for r in selected:
        city[r["city"]] += r["net"]
    net = sum(city.values())
    starts = {month(r["origin"], -i) for r in selected for i in range(6)}
    best = max(
        [0]
        + [
            sum(
                r["net"]
                for r in selected
                if start <= r["origin"][:7] <= month(start + "-01", 5)
            )
            for start in starts
        ]
    )
    return {
        "audit": {a: summarize(rows, a) for a in "PBCD"},
        "matched": {k: reassign(rows, k) for k in ("origin", "city", "sources")},
        "drop_city": net - max([0, *city.values()]),
        "drop_six": net - best,
        "early": sum(r["net"] for r in selected if r["origin"] < last),
        "cross": sum(r["parent"] for r in selected),
        "mae_sum": fsum(r["delta"] for r in selected),
    }


def assess(tape, g, targets, parent, weekly, only_new):
    result = {}
    pooled = []
    for k in GROUPS:
        ref = parent["all"][k]
        rows = [
            v for r in ref["ledger"] if (v := recast(r, weekly, only_new)) is not None
        ]
        pooled.extend({**r, "group": k} for r in rows)
        study = result[k] = audit(rows, tape[-5][0])
        study["ledger"] = rows
        for tag, i in (("all", 0 if k == "primary" else 19), ("recent", -70)):
            subset = [r for r in rows if r["origin"] >= tape[i][0]]
            z = study[tag] = evaluate(tape[i:], g["groups"][k], targets, subset)
            old = ref[tag]["scores"]
            if any(z["scores"][a] != old[a] for a in "JAR") or (
                weekly is None and z["scores"]["P"] != old["D"]
            ):
                raise ValueError("changed parent scores")
    result["pooled"] = audit(pooled, tape[-5][0])
    return result


def replay(g, stage, cal, old, parent, sources):
    tape = calls(g, old, stage, cal)
    targets = labels(g["windows"], cal)
    out = {"checks": {"independent": False}}
    for name, weekly, only_new in (
        ("original", None, False),
        ("weekly", sources["0"], False),
        ("new", sources["0"], True),
        ("late", sources["7"], True),
    ):
        out[name] = assess(tape, g, targets, parent, weekly, only_new)
    for k in GROUPS:
        q = out["original"][k]
        p = q["audit"]["P"]
        good = (
            min(
                p["adverse"],
                p["spaced"],
                p["drop_year"],
                q["drop_six"],
                q["drop_city"],
                q["early"],
                out["new"][k]["audit"]["P"]["net"],
                out["late"][k]["audit"]["P"]["net"],
            )
            > 0
        )
        for tag in ("all", "recent"):
            s = q[tag]["scores"]
            for a in "JRB":
                good &= (
                    s["P"]["hits"] > s[a]["hits"]
                    and s["P"]["coverage"] >= s[a]["coverage"]
                    and s["P"]["mae"] <= s[a]["mae"]
                )
        out["checks"][k] = good
    return out
