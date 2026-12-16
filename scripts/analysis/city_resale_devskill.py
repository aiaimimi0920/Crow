"""One seat per weak market, with a strictly earlier nonoverlapping learning set."""

from collections import defaultdict
from datetime import date
from math import prod
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_bullrelease import passes
from .city_resale_devflow import board
from .city_resale_devquote import assess
from .city_resale_landentry import GROUPS, labels, ledger
from .city_resale_streakjoint import calls
from .city_resale_whmix import month


def independent(rows):
    keep = []
    end = ""
    components = []
    for t, n, v in rows:
        if not keep or month(keep[-1][0], 6) <= t[:7]:
            keep.append([t, n, v])
        if t[:7] >= end:
            components.append([month(t, 1), month(t, 6)])
        else:
            components[-1][1] = month(t, 6)
        end = month(t, 6)
    return {
        "episodes": components,
        "months": [r[0] for r in keep],
        "accuracy": [mean(col) for col in zip(*(r[2] for r in keep), strict=True)],
    }


def unique(scores):
    best = max(scores.values())
    keys = [k for k, v in scores.items() if v == best]
    return keys[0] if len(keys) == 1 else None


def learn(prior, blocked, reference, issued, cal):
    data = []
    for t, k in prior:
        if k in blocked or month(t, 6) >= reference:
            continue
        if data and month(data[-1][0], 6) > t[:7]:
            continue
        start = date.fromisoformat(t).replace(day=1)
        dates = [add_months(start, i) for i in range(1, 7)]
        if any(str(cal[d][0]) >= issued for d in dates):
            continue
        change = prod(cal[d][1][k] for d in dates)
        data.append(
            [t, k, str(cal[dates[-1]][0]), (change > 10**18) - (change < 10**18)]
        )
    return data


def plan(tape, g, s, cal, original, quotes, bars, gap):
    members = defaultdict(set)
    for group in GROUPS:
        for r in gap[group]["repeat"]["ledger"]:
            if r["peer"] is not None:
                members[r["origin"]].add(r["city"])
    prior = defaultdict(list)
    moves = {}
    for i, (t, at, cells) in enumerate(tape):
        keys = members[t]
        if len(keys) < 3:
            continue
        q = original["quotes"][t]
        if q["interval"] != [tape[i - 1][1], at]:
            raise ValueError("different sessions")
        b = board(q, quotes, bars)
        lead = unique({k: cells[k]["R"] for k in keys})
        low = unique({k: -b[k][1] for k in keys})
        choices = {"P": low if low == lead else None, "B": lead, "C": low}
        rows = moves[t] = {}
        m = g["windows"][i]["reference_month"]
        for k in sorted(keys):
            if direction(-cells[k]["R"] / 2) != 1:
                raise ValueError("lost coverage")
            training = {}
            actions = ""
            for a, j in choices.items():
                if k != j:
                    continue
                data = learn(prior[a], set(g["groups"]["primary"]) | {k}, m, at, cal)
                training[a] = data
                if len(data) >= 3 and sum(v[-1] > 0 for v in data) > len(data) / 2:
                    actions += a
            if "P" in training:
                actions += "D"
            rows[k] = {
                "stage": s,
                "month": m,
                "actions": actions,
                "history": training,
                "score": [float(b[k][1])],
                "weak": True,
                "forecast": cells[k]["R"],
            }
        for a, k in choices.items():
            if k:
                prior[a].append((t, k))
    return moves


def potential(rows):
    by = defaultdict(list)
    for r in rows:
        by[r["origin"]].append(r)
    out = {}
    for tag in ("all", "mixed", "rest"):
        months = []
        for t, batch in by.items():
            signs = {r["net"] for r in batch}
            if tag != "all" and (tag == "mixed") != ({1, -1} <= signs):
                continue
            months.append([t, max(signs)])
        keys = {t for t, _ in months}
        data = [r for r in rows if r["origin"] in keys]
        result = out[tag] = {
            "n": len(months),
            "required": sum(v for _, v in months),
            "optional": sum(v > 0 for _, v in months),
        }
        for a in "PBC":
            keep = [r for r in data if a in r["history"]]
            result[a] = {
                "n": len(keep),
                "up": sum(r["net"] > 0 for r in keep),
                "net": sum(r["net"] for r in keep),
                "ready": sum(len(r["history"][a]) >= 3 for r in keep),
                "approved": sum(a in r["actions"] for r in keep),
            }
    return out


def replay(panel, old, cal, parent, original, quotes, bars, gap):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        moves = plan(tape, g, s, cal, original[s], quotes, bars, gap[s])
        targets = labels(g["windows"], cal)
        rows = ledger(tape, moves, targets)
        z = out[s] = {
            "checks": {"independent": False},
            "opportunity": potential(rows),
            "separated": independent(parent[s]["ranking"]["all"]["monthly"]),
        }
        for group in GROUPS:
            seq = tape if group == "primary" else tape[19:]
            keys = g["groups"][group]
            subset = [r for r in rows if r["city"] in keys]
            z[group] = assess(seq, keys, targets, subset, parent[s][group])
    for group in GROUPS:
        rows = [r for z in out.values() for r in z[group]["ledger"]]
        for z in out.values():
            q = z[group]
            q["paired"] = dedup(rows, "P")
            q["other"] = {a: dedup(rows, a) for a in "BCD"}
            z["checks"][group] = passes(q) and all(
                q[tag]["scores"]["P"]["hits"] > q[tag]["scores"]["B"]["hits"]
                for tag in ("all", "recent")
            )
    return out
