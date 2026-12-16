"""Sector breadth as a calendar gate. Rank original forecasts before considering the gate."""

from collections import defaultdict

from .city_resale_bullmix import dedup
from .city_resale_bullrelease import passes
from .city_resale_devflow import board
from .city_resale_devquote import assess
from .city_resale_devskill import unique
from .city_resale_landentry import GROUPS, labels, ledger
from .city_resale_streakjoint import calls
from .city_resale_whmix import month


def signal(old, now, k):
    keys = sorted((old.keys() & now.keys()) - {k})
    n = len(keys)
    counts = [[sum(v[j][i] > 0 for j in keys) for v in (old, now)] for i in range(3)]

    def turn(i):
        a, b = counts[i]
        return 2 * a <= n and 3 * b >= 2 * n

    flags = ""
    if n >= 5:
        flags = (
            ("P" if turn(0) else "")
            + ("B" if 3 * counts[0][1] >= 2 * n else "")
            + ("C" if turn(1) else "")
            + ("D" if turn(2) else "")
        )
    return {"actions": flags, "counts": counts, "score": keys}


def prepare(tape, g, s, original, quotes, bars, gap):
    sets = defaultdict(lambda: defaultdict(list))
    for group in GROUPS:
        for r in gap[group]["repeat"]["ledger"]:
            sets[r["origin"]][group].append(r["city"])
            if r["peer"] is not None:
                sets[r["origin"]]["quoted"].append(r["city"])
    moves = defaultdict(dict)
    pools = defaultdict(list)
    previous = {}
    last = False
    for i in range(20, len(tape)):
        t, at, cells = tape[i]
        q = original["quotes"][t]
        if q["interval"] != [tape[i - 1][1], at]:
            raise ValueError("different price clock")
        scores = board(q, quotes, bars)
        now = {k: (v[0], v[1], q["votes"][k][0]) for k, v in scores.items()}
        same = "P" in signal(previous, now, None)["actions"]
        for name, keys in sets[t].items():
            if len(keys) < 3:
                continue
            leader = unique({k: cells[k]["R"] for k in keys})
            v = signal(previous, now, leader)
            pools[name].append(
                {
                    "origin": t,
                    "city": leader,
                    "keys": sorted(keys),
                    "pulse": "P" in v["actions"] and leader is not None,
                    "same": same,
                    "lagged": last,
                }
            )
            if leader and name != "quoted":
                moves[t][leader] = {
                    **v,
                    "weak": True,
                    "stage": s,
                    "month": g["windows"][i]["reference_month"],
                    "forecast": cells[leader]["R"],
                }
        previous = now
        last = same
    return moves, pools


def timing(records, targets):
    rows = []
    for rec in records:
        t, k = rec["origin"], rec["city"]
        vals = {j: targets[t, j][0] for j in rec["keys"]}
        best = max(vals.values())
        net = 0 if not k else int(vals[k] > 0) - int(vals[k] < 0)
        rows.append({**rec, "best": int(best > 0) - int(best < 0), "net": net})

    def total(v):
        return [
            len(v),
            sum(r["best"] > 0 for r in v),
            sum(r["best"] < 0 for r in v),
            sum(r["net"] for r in v),
            sum(r["best"] for r in v),
        ]

    out = {"rows": rows, "all": total(rows)}
    for name in ("pulse", "same", "lagged"):
        picked = [r for r in rows if r[name]]
        spaced = []
        for r in picked:
            if not spaced or month(spaced[-1]["origin"], 6) <= r["origin"][:7]:
                spaced.append(r)
        out[name] = {
            "on": total(picked),
            "off": total([r for r in rows if not r[name]]),
            "spaced": total(spaced),
        }
    return out


def replay(panel, old, cal, parent, original, quotes, bars, gap):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        moves, pools = prepare(tape, g, s, original[s], quotes, bars, gap[s])
        targets = labels(g["windows"], cal)
        rows = ledger(tape, moves, targets)
        z = out[s] = {
            "checks": {"independent": False},
            "timing": {k: timing(pools[k], targets) for k in (*GROUPS, "quoted")},
        }
        prior = parent[s]["opportunity"]["all"]
        if z["timing"]["quoted"]["all"] != [
            prior["n"],
            prior["optional"],
            prior["optional"] - prior["required"],
            prior["B"]["net"],
            prior["required"],
        ]:
            raise ValueError("different opportunity set")
        for group in GROUPS:
            seq = tape if group == "primary" else tape[19:]
            keys = g["groups"][group]
            subset = [r for r in rows if r["city"] in keys]
            q = z[group] = assess(seq, keys, targets, subset, parent[s][group])
            if q["all"]["audit"]["P"]["net"] != z["timing"][group]["pulse"]["on"][3]:
                raise ValueError("different score")
    for group in GROUPS:
        rows = [r for z in out.values() for r in z[group]["ledger"]]
        for z in out.values():
            q = z[group]
            q["paired"] = dedup(rows, "P")
            q["other"] = {a: dedup(rows, a) for a in "BCD"}
            z["checks"][group] = passes(q)
    return out
