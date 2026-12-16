"""Account for T first falls already corrected upstream, on the same city and same table."""

from collections import Counter

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_bulltwin import aligned
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_synthbase import score
from .city_resale_synthfold import amount, passes
from .city_resale_synthgap import outside
from .city_resale_synthrate import capped, signal
from .city_resale_synthshock import markets, matched
from .city_resale_turnfern import settle
from .city_resale_whmix import month


def route(old, cap):
    if direction(cap) >= 0:
        return "held" if direction(cap) > 0 else "flat"
    return {1: "fresh", -1: "already", 0: "from_zero"}[old]


def flags(path, win, l):
    if not win or path in ("held", "flat"):
        return ""
    return (
        "P"
        + ("B" if path == "fresh" else "")
        + ("C" if path == "already" else "")
        + ("D" if l > 0 else "")
    )


def plan(tape, s, signs, folds, totals, caps):
    rows = []
    for i in range(22, len(tape)):
        u, previous, before = tape[i - 1]
        t, day, cells = tape[i]
        if (
            previous >= day
            or month(t, -1) != u[:7]
            or len(cells) != 68
            or before.keys() != cells.keys()
        ):
            raise ValueError("inconsistent signatures")
        for k in sorted(cells):
            if not signs[i - 1][k]["T"] > 0 > signs[i][k]["T"]:
                continue
            names = [a for a, keys in folds.items() if k in keys] or list(folds)
            votes = [a for a in names if signal(totals[t][a])]
            win = len(votes) * 2 > len(names)
            f = cells[k]["R"]
            old = direction(before[k]["R"])
            cap = caps[t, k]
            path = route(old, cap)
            l = signs[i][k]["L"]
            actions = flags(path, win, l)
            rows.append(
                {
                    "origin": t,
                    "stage": s,
                    "issued": day,
                    "month": month(t, -2 if s == "initial" else -1),
                    "city": k,
                    "R": f,
                    "prior": old,
                    "pair": [signs[i - 1][k], signs[i][k]],
                    "L": l,
                    "cap": cap,
                    "path": path,
                    "h": -1,
                    "votes": votes,
                    "win": win,
                    "actions": actions,
                    "value": amount(f, cap) if actions else cap,
                }
            )
    return rows


def flow(rows):
    by = Counter()
    for r in rows:
        by[r["origin"]] += r["net"]
    drops = Counter()
    for t, v in by.items():
        for j in range(6):
            drops[month(t, -j)] += v
    net = by.total()
    hits = {
        a: sum(direction(r[a]) == direction(r["y"]) for r in rows)
        for a in ("L", "R", "cap", "value")
    }
    hits["T"] = sum(r["net"] < 0 for r in rows)
    return {
        "n": len(rows),
        "hits": hits,
        "net": net,
        "monthly": dict(by),
        "drop_six": net - max([0, *drops.values()]),
    }


def assess(rows, tape, previous):
    old = {(r["origin"], r["city"]) for r in previous["ledger"] if "P" in r["actions"]}
    if old != {(r["origin"], r["city"]) for r in rows if "B" in r["actions"]}:
        raise ValueError("changed simultaneous turns")
    yes = [r for r in rows if r["win"]]
    q = {
        "ledger": rows,
        "all_T": flow(rows),
        "yes": flow(yes),
        "no": flow([r for r in rows if not r["win"]]),
        "parts": {
            p: flow([r for r in yes if r["path"] == p])
            for p in ("held", "flat", "fresh", "already", "from_zero")
        },
    }
    for tag, test in (
        ("all", lambda r: True),
        ("recent", lambda r: r["origin"] >= tape[-70][0]),
        ("late", lambda r: r["origin"] >= tape[-52][0]),
        ("outside", lambda r: outside(r["origin"])),
        ("other", lambda r: r["city"] != "北京"),
    ):
        base = previous[tag]
        v = q[tag] = score([r for r in rows if test(r)], base, tape[-5][0])
        v["scores"]["fold"] = base["scores"]["fold"]
        if v["scores"]["B"] != base["scores"]["P"]:
            raise ValueError("different prior forecast")
    return q


def qualify(q):
    if not passes(q):
        return False
    for tag in ("all", "recent"):
        s = q[tag]["scores"]
        for a in ("B", "C", "fold"):
            if (
                s["P"]["hits"] <= s[a]["hits"]
                or s["P"]["coverage"] < s[a]["coverage"]
                or s["P"]["mae"] > s[a]["mae"]
            ):
                return False
    return True


def replay(panel, old, cal, prior, twin, span, mirror):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        signs = aligned(g, twin[s])
        folds, totals = markets(tape, g["groups"])
        caps = capped(tape, g["groups"], span[s], mirror[s])
        rows = plan(tape, s, signs, folds, totals, caps)
        targets = labels(g["windows"], cal)
        settle(rows, targets, cal)
        for r in rows:
            y = r["y"] = targets[r["origin"], r["city"]][0]
            loss = abs(y - r["cap"])
            r.update(delta=abs(y - r["value"]) - loss, half=abs(y + r["value"]) - loss)
        z = out[s] = {"checks": {"independent": False}}
        for a in GROUPS:
            part = [r for r in rows if r["city"] in g["groups"][a]]
            z[a] = assess(part, tape, prior[s][a])
        first, second = (
            [{**r, "overlap": False} for r in z[a]["ledger"]]
            for a in ("other48", "market16")
        )
        z["comparison"] = matched(first, second, False)
    for a in GROUPS:
        rows = [r for z in out.values() for r in z[a]["ledger"]]
        pair = dedup(rows, "P")
        candidates = dedup([{**r, "actions": "P"} for r in rows if r["win"]], "P")
        for z in out.values():
            q = z[a]
            q.update(paired=pair, candidates=candidates)
            z["checks"][a] = qualify(q)
    return out
