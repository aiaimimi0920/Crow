"""Separate a new outright reversal from later disagreement with the same local basket."""

from datetime import date
from math import fsum, prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_streakjoint import calls
from .city_resale_synthgap import outside, qualify
from .city_resale_turnfern import settle
from .city_resale_volpresence import pressure
from .city_resale_whmix import month


def decision(turn, d, folds, changes):
    if folds.keys() != changes.keys() or len(folds) not in (2, 3):
        raise ValueError("incomplete folds")
    good = [k for k, (m, _, _, v) in folds.items() if d * m > 0 and d * v < 0]
    local = len(good) == len(folds)
    robust = all(d * z[3] < 0 for z in folds.values())
    faster = all(d * x < 0 for x in changes.values())
    missing = sorted(set(folds) - set(good))
    return (
        ("P" if turn and local else "")
        + ("B" if not turn and local else "")
        + ("C" if turn and local and faster else "")
        + ("D" if turn and robust else "")
    ), (missing[0] if turn and len(missing) == 1 else None)


def movement(k, weights, months):
    def change(j):
        return (months[-1][j] - months[0][j]) * prod(v[j] for v in months[1:3])

    return change(k) * sum(weights.values()) - sum(
        w * change(j) for j, w in weights.items()
    )


def plan(tape, prior, cal):
    index = {t: i for i, (t, _, _) in enumerate(tape)}
    rows = []
    for a in prior["ledger"]:
        t, k = a["origin"], a["city"]
        i = index[t]
        u, previous, old = tape[i - 1]
        _, day, now = tape[i]
        f = now[k]["R"]
        d = direction(f)
        if (
            i < 20
            or month(t, -1) != u[:7]
            or previous >= day
            or f != a["R"]
            or day != a["issued"]
        ):
            raise ValueError("not the same turn")
        m = date.fromisoformat(a["month"] + "-01")
        ms = [add_months(m, j) for j in range(-3, 1)]
        if any(str(cal[j][0]) > day for j in ms):
            raise ValueError("not yet public")
        prices = [cal[j][1] for j in ms]
        baskets = {key: z["near"] for key, z in a["folds"].items()}
        change = {
            key: movement(k, z["weights"], prices) for key, z in a["folds"].items()
        }
        turn = direction(old[k]["R"]) * d < 0
        flags, extra = decision(turn, d, baskets, change)
        if ("D" in flags) != (turn and "P" in a["actions"]):
            raise ValueError("changed stress test")
        if flags and direction(-f / 2) != -d:
            raise ValueError("lost direction")
        r = {j: a[j] for j in ("city", "origin", "stage", "issued", "month", "R", "h")}
        r.update(actions=flags, turn=turn, old=old[k]["R"], extra=extra, changes=change)
        rows.append(r)
    return rows


def summary(rows):
    return {
        "n": len(rows),
        "net": sum(r["net"] for r in rows),
        "adverse": sum(r["adverse"] for r in rows),
        "half": fsum(r["half"] for r in rows),
        "flip": fsum(r["delta"] for r in rows),
    }


def detail(rows):
    data = {a: [r for r in rows if a in r["actions"]] for a in "PBCD"}
    data["extra"] = [r for r in rows if r["extra"] is not None]
    return {
        a: {
            key: summary([r for r in part if r["h"] == d])
            for key, d in (("down", -1), ("up", 1))
        }
        for a, part in data.items()
    }


def assess(seq, keys, targets, prior, rows):
    q = {"ledger": rows}
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        part = [r for r in rows if r["origin"] >= seq[i][0]]
        v = q[tag] = evaluate(seq[i:], keys, targets, part)
        if any(v["scores"][a] != prior[tag]["scores"][a] for a in "JR"):
            raise ValueError("unpaired comparison")
        v["previous"] = prior[tag]["previous"]
        v["original"] = prior[tag]["scores"]["P"]
        v["audit"] = {a: pressure(part, a, seq[-5][0]) for a in "PBCD"}
        v["detail"] = detail(part)
    q["outside"] = evaluate(
        [v for v in seq if outside(v[0])],
        keys,
        targets,
        [r for r in rows if outside(r["origin"])],
    )
    q["other"] = evaluate(
        seq,
        [k for k in keys if k != "北京"],
        targets,
        [r for r in rows if r["city"] != "北京"],
    )
    return q


def passes(q):
    if (
        not qualify(q)
        or q["other"]["scores"]["P"]["hits"] <= q["other"]["scores"]["R"]["hits"]
    ):
        return False
    for tag in ("all", "recent"):
        a, b = q[tag]["scores"]["P"], q[tag]["original"]
        if (
            a["hits"] <= b["hits"]
            or a["mae"] > b["mae"]
            or a["coverage"] < b["coverage"]
        ):
            return False
    return True


def replay(panel, old, cal, previous):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        planned = {name: plan(tape, previous[s][name], cal) for name in GROUPS}
        targets = labels(g["windows"], cal)
        z = out[s] = {"checks": {"independent": False}}
        for group, rows in planned.items():
            seq = tape if group == "primary" else tape[19:]
            settle(rows, targets, cal)
            z[group] = assess(
                seq, g["groups"][group], targets, previous[s][group], rows
            )
    for group in GROUPS:
        pair = dedup([r for z in out.values() for r in z[group]["ledger"]], "P")
        for z in out.values():
            q = z[group]
            q["paired"] = pair
            z["checks"][group] = passes(q)
    return out
