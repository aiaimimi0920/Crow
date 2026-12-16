"""Compare simple and full model timing on identical 32-city markets and months."""

from collections import defaultdict
from statistics import fmean

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_bulltwin import aligned
from .city_resale_fernfold import panels
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_synthbase import score
from .city_resale_synthfold import passes
from .city_resale_synthgap import outside
from .city_resale_synthrate import count, donors, settle_calls, signal
from .city_resale_whmix import month


def flags(approvals, old, new):
    if len(approvals) not in (1, 3):
        raise ValueError("missing market comparison")
    if sum(approvals) * 2 <= len(approvals):
        return ""
    return (
        ("P" if old["T"] > 0 > new["T"] else "")
        + "B"
        + ("C" if old["L"] > 0 > new["L"] else "")
        + ("D" if new["T"] > 0 else "")
    )


def markets(tape, groups):
    folds = panels(groups)
    folds.pop("simple")
    pools = {
        i: sorted(set(groups["other48"]) - set(members)) for i, members in folds.items()
    }
    totals = {}
    for i in range(22, len(tape)):
        t = tape[i][0]
        totals[t] = {}
        for name, keys in pools.items():
            transitions = [
                count(tape[a - 1][2], tape[a][2], keys) for a in range(i - 2, i + 1)
            ]
            totals[t][name] = list(map(sum, zip(*transitions, strict=True)))
    return folds, totals


def plan(tape, previous, signs, folds, totals):
    by_month = {t: i for i, (t, _, _) in enumerate(tape)}
    rows = []
    for a in previous["ledger"]:
        k, t = a["city"], a["origin"]
        i = by_month[t]
        u, before, old = tape[i - 1]
        _, day, cells = tape[i]
        if not (
            before < day == a["issued"]
            and month(t, -1) == u[:7]
            and cells[k]["R"] == a["R"]
            and direction(old[k]["R"]) > 0 > direction(a["R"])
        ):
            raise ValueError("different risk set")
        names = [n for n, v in folds.items() if k in v] or list(folds)
        rates = {n: totals[t][n] for n in names} if i >= 22 else {}
        if len(names) == 1 and rates.get(names[0]) != a["quarter"]:
            raise ValueError("inconsistent 32-city tape")
        if bool(rates) != (a["quarter"] is not None):
            raise ValueError("different warmup")
        votes = [n for n, v in rates.items() if signal(v)]
        pair = [{j: signs[x][k][j] for j in "TL"} for x in (i - 1, i)]
        mask = flags([n in votes for n in rates], *pair) if rates else ""
        r = {
            j: a[j]
            for j in (
                "origin",
                "city",
                "stage",
                "month",
                "issued",
                "R",
                "h",
                "value",
                "cap",
                "overlap",
                "market",
            )
        }
        r.update(
            rates=rates,
            votes=votes,
            pair=pair,
            mask=mask,
            actions="" if a["overlap"] else mask,
        )
        rows.append(r)
    return rows


def matched(full, simple, require):
    def collect(rows):
        out = defaultdict(dict)
        for r in rows:
            if r["overlap"]:
                continue
            a, b = r["pair"]
            if require and not a["T"] > 0 > b["T"]:
                continue
            for name in r["votes"]:
                out[r["origin"], name][r["city"]] = r["net"]
        return out

    one, two = collect(full), collect(simple)
    details = []
    months = defaultdict(list)
    for t, name in sorted(one.keys() & two.keys()):
        pair = [x[t, name] for x in (one, two)]
        means = [fmean(c.values()) for c in pair]
        months[t].append(means)
        details.append([t, name, *pair])
    levels = {
        t: [fmean(col) for col in zip(*batch, strict=True)]
        for t, batch in months.items()
    }
    diff = {t: b - a for t, (a, b) in levels.items()}
    drops = []
    for t in diff:
        for offset in range(-5, 1):
            start = month(t, offset)
            others = [
                v for u, v in diff.items() if not start <= u[:7] <= month(t, offset + 5)
            ]
            if others:
                drops.append(fmean(others))
    return {
        "rows": details,
        "monthly": levels,
        "average": [fmean(col) for col in zip(*levels.values(), strict=True)],
        "drop_six": min(drops + [fmean(diff.values())]) if drops else None,
    }


def breakdown(rows):
    parts = defaultdict(list)
    for r in rows:
        a = r["actions"]
        if "B" not in a:
            continue
        parts["turn" if "P" in a else "positive" if "D" in a else "other"].append(r)
        parts["".join(j for j in "PC" if j in a) or "neither"].append(r)
    return {j: [len(v), sum(r["net"] for r in v)] for j, v in parts.items()}


def assess(rows, tape, previous):
    q = {"ledger": rows, "parts": breakdown(rows)}
    for tag, test in (
        ("all", lambda r: True),
        ("recent", lambda r: r["origin"] >= tape[-70][0]),
        ("late", lambda r: r["origin"] >= tape[-52][0]),
        ("outside", lambda r: outside(r["origin"])),
        ("other", lambda r: r["city"] != "北京"),
    ):
        base = previous[tag]
        z = q[tag] = score([r for r in rows if test(r)], base, tape[-5][0])
        z["scores"].update(
            fold=base["scores"]["fold"],
            rate=base["scores"]["P"],
            quarter=base["scores"]["C"],
        )
    return q


def qualify(q, simple):
    if simple and any(
        ("P" in r["actions"]) != ("C" in r["actions"]) for r in q["ledger"]
    ):
        raise ValueError("invented full model")
    if not passes(q):
        return False
    for tag in ("all", "recent"):
        v = q[tag]["scores"]
        for a in ("fold", "rate", "quarter", "B", "C"):
            if a == "C" and simple:
                continue
            if (
                v["P"]["hits"] <= v[a]["hits"]
                or v["P"]["mae"] > v[a]["mae"]
                or v["P"]["coverage"] < v[a]["coverage"]
            ):
                return False
    return True


def replay(panel, old, cal, prior, twin):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        signs = aligned(g, twin[s])
        folds, totals = markets(tape, g["groups"])
        pools = donors(g["groups"])
        plans = {a: plan(tape, prior[s][a], signs, folds, totals) for a in GROUPS}
        targets = labels(g["windows"], cal)
        z = out[s] = {"checks": {"independent": False}}
        for a, rows in plans.items():
            settle_calls(rows, targets, pools, cal)
            z[a] = assess(rows, tape, prior[s][a])
        z["comparison"] = {
            tag: matched(plans["other48"], plans["market16"], turn)
            for tag, turn in (("all", False), ("turn", True))
        }
    for a in GROUPS:
        pair = dedup([r for z in out.values() for r in z[a]["ledger"]], "P")
        for z in out.values():
            q = z[a]
            q["paired"] = pair
            z["checks"][a] = qualify(q, a == "market16")
    return out
