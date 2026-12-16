"""Exit warnings after consecutive bearish monthly calls. Never reuse their outcomes."""

from collections import Counter
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_bearvintage import durations
from .city_resale_flatfill import history
from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_loadbridge import adverse
from .city_resale_streakjoint import calls
from .city_resale_volpresence import pressure


def classify(span, weak, counts):
    bear = all(
        n >= 3 and down * 2 > n and falling * 2 > n for n, down, falling in counts
    )
    long = span >= 6
    return (
        ("P" if long and weak and bear else "")
        + ("B" if not long and weak and bear else "")
        + ("C" if long and bear else "")
        + ("D" if long and weak else "")
    )


def prepare(tape, g, cal, stage):
    spans = durations(tape)
    pools = [set(g["groups"][j]) for j in ("joint", "market16")]
    members = set.union(*pools)
    out = {}
    for i, (t, day, cells) in enumerate(tape):
        rows = out[t] = {}
        if i == 0:
            continue
        u, before, old = tape[i - 1]
        if old.keys() != members or cells.keys() != members:
            continue
        months = history(cal, g["windows"][i], 2 if stage == "initial" else 1)
        if not before < str(cal[months[-1]][0]) <= day:
            raise ValueError("not a fresh print")
        latest = cal[months[-1]][1]
        for k, r in cells.items():
            if direction(r["R"]) != 1:
                continue
            n = spans[u].get(k)
            prior = out[u].get(k)
            if n:
                counts = []
                for pool in pools:
                    peers = (pool & spans[u].keys()) - {k}
                    counts.append(
                        [
                            len(peers),
                            len(peers & spans[t].keys()),
                            sum(latest[j] < 1000 for j in peers),
                        ]
                    )
                upper = prod(2 * cal[m][1][k] + 1 for m in months)
                rows[k] = {
                    "actions": classify(n, upper < 2000**3, counts),
                    "source": t,
                    "span": n,
                    "counts": counts,
                    "upper": upper,
                }
            elif prior and prior["source"] == u:
                rows[k] = prior
    return out


def settle(tape, moves, targets, cal):
    result = []
    for t, day, cells in tape:
        m = date.fromisoformat(t).replace(day=1)
        for k, r in moves[t].items():
            f = cells[k]["R"]
            if direction(-f / 2) != -1:
                raise ValueError("lost coverage")
            y = targets[t, k][0]
            ticks = [cal[add_months(m, i)][1][k] for i in range(1, 7)]
            result.append(
                {
                    **r,
                    "origin": t,
                    "issued": day,
                    "city": k,
                    "forecast": f,
                    "net": -direction(y),
                    "adverse": adverse(ticks, 1),
                    "delta": abs(y + f / 2) - abs(y - f),
                    "h": 1,
                }
            )
    return result


def trajectories(rows, long):
    first = {
        (r["origin"], r["city"]): r["net"]
        for r in rows
        if r["origin"] == r["source"] and (r["span"] >= 6) == long
    }
    transitions = Counter()
    for r in rows:
        k = r["source"], r["city"]
        if r["origin"] != r["source"] and k in first:
            transitions[str(-first[k]) + ":" + str(-r["net"])] += 1
    return {
        "n": len(first),
        "wrong": sum(v > 0 for v in first.values()),
        "right": sum(v < 0 for v in first.values()),
        "pairs": dict(transitions),
    }


def assess(tape, keys, targets, rows, baseline):
    out = {"ledger": rows}
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        seq = tape[i:]
        part = [r for r in rows if r["origin"] >= seq[0][0]]
        v = out[tag] = {"previous": baseline["first"][tag]["previous"]}
        for name, long in (("long", True), ("short", False)):
            v[name] = trajectories(part, long)
        for mode, subset in (
            ("once", [r for r in part if r["source"] == r["origin"]]),
            ("second", [r for r in part if r["source"] != r["origin"]]),
            ("both", part),
        ):
            q = v[mode] = evaluate(seq, keys, targets, subset)
            if any(
                q["scores"][a] != baseline["first"][tag]["scores"][a] for a in "JAR"
            ):
                raise ValueError("different comparison")
            q["audit"] = {a: pressure(subset, a, tape[-5][0]) for a in "PBCD"}
            q["outside"] = {
                a: sum(
                    r["net"]
                    for r in subset
                    if a in r["actions"] and r["origin"][:4] not in ("2014", "2021")
                )
                for a in "PBCD"
            }
    return out


def passes(result, mode):
    q = result["all"][mode]
    p = q["audit"]["P"]
    if min(p["adverse"], p["drop_city"], p["drop_six"], q["outside"]["P"]) <= 0:
        return False
    for tag in ("all", "recent"):
        z = result[tag]
        s = z[mode]["scores"]
        for base in (s["J"], s["R"], z["previous"]):
            if (
                s["P"]["hits"] <= base["hits"]
                or s["P"]["mae"] > base["mae"]
                or s["P"]["coverage"] < base["coverage"]
            ):
                return False
        if mode == "both" and z["second"]["audit"]["P"]["net"] <= 0:
            return False
    return True


def replay(panel, old, cal, parent):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        moves = prepare(tape, g, cal, s)
        targets = labels(g["windows"], cal)
        rows = settle(tape, moves, targets, cal)
        result = out[s] = {"checks": {"independent": False}}
        for group in GROUPS:
            seq = tape if group == "primary" else tape[19:]
            keys = g["groups"][group]
            z = result[group] = assess(
                seq,
                keys,
                targets,
                [r for r in rows if r["city"] in keys],
                parent[s][group],
            )
            for mode in ("once", "both"):
                result["checks"][group + "_" + mode] = passes(z, mode)
    return out
