"""Identify the source of each exit before scoring the market veto."""

from collections import Counter
from itertools import pairwise

from .city_direction import direction
from .city_resale_bearexit import prepare, settle
from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_streakjoint import calls
from .city_resale_volpresence import pressure

LAYERS = "NUXZBLJAR"


def annotate(path, prior, market, sale, issued):
    if path[-1] != 1 or len(path) != len(LAYERS):
        raise ValueError("not a positive exit")
    last = "N"
    for i, (before, after) in enumerate(pairwise(path), 1):
        if before <= 0 < after:
            last = LAYERS[i]
    info = None
    if last == "B":
        if not sale or sale["issued"] != issued or sale["forecast"]["B"] <= 0:
            raise ValueError("unmatched sales bridge")
        volume = sale["volume"]
        if volume and volume["published"] >= issued:
            raise ValueError("unavailable volume")
        info = {
            "credit": sale["credit"],
            "cut": sale["cut"],
            "volume": ([volume["type"], volume["published"]] if volume else None),
        }
    a = ""
    if market:
        a = (
            ("P" if path[0] > 0 else "")
            + ("B" if last != "B" else "")
            + "C"
            + ("D" if path[0] > 0 and prior < 0 else "")
        )
    return {"signs": path, "prior": prior, "last": last, "sale": info, "actions": a}


def classify(tape, moves, paths, sales):
    book = {
        (r["origin"], r["city"]): r
        for j in ("joint", "market16")
        for r in sales["results"][j]["ledger"]
    }
    out = {}
    for (u, _, _), (t, issued, now) in pairwise(tape):
        rows = out[t] = {}
        for k, r in moves[t].items():
            if r["source"] != t:
                continue
            market = all(n >= 3 and 2 * min(a, b) > n for n, a, b in r["counts"])
            if ("C" in r["actions"]) != (r["span"] >= 6 and market):
                raise ValueError("changed veto")
            path = [paths[t, k][a] for a in LAYERS[:-1]] + [direction(now[k]["R"])]
            info = annotate(path, paths[u, k]["N"], market, book.get((t, k)), issued)
            rows[k] = {**r, **info}
    out[tape[0][0]] = {}
    return out


def describe(rows, last):
    chosen = [r for r in rows if "P" in r["actions"]]
    months = Counter(r["origin"] for r in chosen)
    peers = [r for r in rows if r["origin"] in months and "P" not in r["actions"]]

    def disjoint(v):
        return [len(v), sum(x["net"] for x in v)]

    groups = {}
    for r in rows:
        key = str(r["signs"][0]) + ":" + r["last"]
        groups.setdefault(key, []).append(r)
    return {
        "audit": {a: pressure(rows, a, last) for a in "PBCD"},
        "paths": {k: disjoint(v) for k, v in groups.items()},
        "same_month": disjoint(peers),
        "switchable": len({r["origin"] for r in peers}),
        "without_bs": disjoint(
            [r for r in chosen if r["city"] not in ("北京", "深圳")]
        ),
        "outside": disjoint(
            [r for r in chosen if r["origin"][:4] not in ("2014", "2021")]
        ),
        "no2015": disjoint([r for r in chosen if r["origin"][:4] != "2015"]),
        "sales": pressure(
            [{**r, "actions": "S"} for r in rows if r["last"] == "B"], "S", last
        ),
    }


def assess(tape, keys, targets, rows, baseline, long):
    z = {}
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        seq = tape[i:]
        part = [r for r in rows if r["origin"] >= seq[0][0]]
        v = z[tag] = evaluate(seq, keys, targets, part)
        prior = baseline[tag]
        v["previous"] = prior["previous"]
        s = prior["once"]["scores"]
        if any(s[a] != v["scores"][a] for a in ("JARC" if long else "JAR")):
            raise ValueError("different comparison")
        v.update(describe(part, tape[-5][0]))
    return z


def passes(z):
    q = z["all"]
    p = q["audit"]["P"]
    if (
        min(
            p["adverse"],
            p["drop_city"],
            p["drop_six"],
            p["early"],
            q["outside"][1],
            q["without_bs"][1],
            q["no2015"][1],
        )
        <= 0
    ):
        return False
    for tag in ("all", "recent"):
        s = z[tag]["scores"]
        for base in (s["J"], s["R"], z[tag]["previous"]):
            if (
                s["P"]["hits"] <= base["hits"]
                or s["P"]["coverage"] < base["coverage"]
                or s["P"]["mae"] > base["mae"]
            ):
                return False
    return True


def replay(panel, old, cal, parent, paths, sales):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        moves = classify(tape, prepare(tape, g, cal, s), paths[s], sales[s])
        targets = labels(g["windows"], cal)
        rows = settle(tape, moves, targets, cal)
        result = out[s] = {"checks": {"independent": False}}
        for group in GROUPS:
            seq = tape if group == "primary" else tape[19:]
            keys = g["groups"][group]
            subset = [r for r in rows if r["city"] in keys]
            z = result[group] = {"ledger": subset}
            for tag, long in (("long", True), ("short", False)):
                z[tag] = assess(
                    seq,
                    keys,
                    targets,
                    [r for r in subset if (r["span"] >= 6) == long],
                    parent[s][group],
                    long,
                )
            result["checks"][group] = passes(z["long"])
    return out
