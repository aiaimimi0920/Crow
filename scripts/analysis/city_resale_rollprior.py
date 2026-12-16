"""Regularize the first-month warning with settled, rather than repeated, evidence."""

from collections import Counter
from fractions import Fraction

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_fernfold import panels
from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_rollcore import diagnostics, qualifies
from .city_resale_rollpath import shrink
from .city_resale_rollpulse import advantage, mixture, training
from .city_resale_streakjoint import calls
from .city_resale_turnfern import settle
from .city_resale_volpresence import pressure


def adjusted(mass, counts):
    total, bad, n, e = counts
    p = mass[2] + mass[3]
    raw = Fraction(bad, total) if total else p
    smooth = (bad + 6 * p) / (total + 6)
    ps = [mixture(mass, (e + 6 * prior) / (n + 6))[0] for prior in (p, raw, smooth)]
    ps.append(mass[1] + mass[3])
    flags = "".join(a for a, v in zip("PBCD", ps, strict=True) if v > Fraction(1, 2))
    return flags, list(map(float, ps))


def decision(a, tables):
    x = tuple(a["state"])
    d = x[0]
    fast, _, slow, u, v = tables[a["pool"]][a["origin"]]
    counts = [fast[d].total(), fast[d][2], fast[x].total(), fast[x][2]]
    mass = shrink(slow[x], slow[d])
    flags, ps = adjusted(mass, counts)
    if (
        (u, v) != (a["latest"], a["last"])
        or ps[1] != a["p"][0]
        or ps[3] != a["p"][3]
        or (("B" in flags) != ("P" in a["actions"]))
    ):
        raise ValueError("changed parent")
    if flags and not direction(-a["R"] / 2):
        raise ValueError("lost direction")
    r = {
        j: a[j]
        for j in (
            "origin",
            "city",
            "stage",
            "issued",
            "month",
            "pool",
            "h",
            "R",
            "prior",
            "mode",
        )
    }
    r.update(actions=flags, p=ps, counts=counts)
    return r


def split(rows):
    changes = Counter()
    for r in rows:
        a = r["actions"]
        action = (
            "both"
            if "P" in a and "B" in a
            else "added"
            if "P" in a
            else "removed"
            if "B" in a
            else "neither"
        )
        changes[action, r["net"]] += 1
    return {
        name: [changes[name, y] for y in (1, -1, 0)]
        for name in ("both", "removed", "added", "neither")
    }


def parts(rows):
    out = {}
    for key in ("none", "small", "large", "seen", "outside"):
        part = []
        for r in rows:
            n = r["counts"][0]
            known = (
                r["city"] == "北京" and r["origin"] >= "2022" and "B" in r["actions"]
            )
            if key in (
                ("none" if not n else "small" if n <= 6 else "large"),
                ("seen" if known else "outside"),
            ):
                part.append(r)
        out[key] = split(part)
    return out


def assess(seq, keys, targets, prior, tables, cal):
    rows = [decision(a, tables) for a in prior["ledger"]]
    settle(rows, targets, cal)
    q = {"ledger": rows}
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        part = [r for r in rows if r["origin"] >= seq[i][0]]
        v = q[tag] = evaluate(seq[i:], keys, targets, part)
        for a, b in ("JJ", "RR", "BP", "DD"):
            if v["scores"][a] != prior[tag]["scores"][b]:
                raise ValueError("different baseline")
        v["previous"] = prior[tag]["previous"]
        v["audit"] = {a: pressure(part, a, seq[-5][0]) for a in "PBCD"}
        v["study"] = diagnostics(part)
        v["advantage"] = advantage(part, seq[i:])
        v["parts"] = parts(part)
    return q


def replay(panel, old, cal, previous):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        full = sorted(g["groups"]["other48"])
        tables = {"full": training(tape, g, s, cal, full)}
        for name, keys in panels(g["groups"]).items():
            if name != "simple":
                tables[name] = training(tape, g, s, cal, sorted(set(full) - set(keys)))
        targets = labels(g["windows"], cal)
        z = out[s] = {"checks": {"independent": False}}
        for group in GROUPS:
            seq = tape if group == "primary" else tape[19:]
            z[group] = assess(
                seq, g["groups"][group], targets, previous[s][group], tables, cal
            )
    for group in GROUPS:
        pair = dedup([r for z in out.values() for r in z[group]["ledger"]], "P")
        for z in out.values():
            q = z[group]
            q["paired"] = pair
            z["checks"][group] = qualifies(q) and all(
                min(v) > 0
                for tag in ("all", "recent")
                for v in q[tag]["advantage"].values()
            )
    return out
