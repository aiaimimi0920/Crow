"""Detect a broad acceleration in signed sales before a possible resale rebound."""

from collections import defaultdict
from datetime import date, timedelta

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_bullrelease import passes
from .city_resale_devpulse import timing
from .city_resale_devquote import assess
from .city_resale_devskill import unique
from .city_resale_landentry import GROUPS, labels, ledger
from .city_resale_streakjoint import calls
from .city_resale_whmix import month


def votes(series, t, issued):
    blocks = []
    dates = []
    conflict = False
    for offset in (0, 12, 24):
        keys = [month(t, -offset - i) for i in range(1, 7)]
        if any(k not in series or series[k][0] >= issued for k in keys):
            break
        rows = [series[k][1] for k in keys]
        blocks.append(
            [
                [sum(r["sales"][i] for r in part) for i in range(2)]
                for part in (rows[:3], rows[3:])
            ]
        )
        if offset < 24:
            dates.extend(series[k][0] for k in keys)
            conflict |= any(any(r["discrepancy"] or []) for r in rows)
    if len(blocks) < 2:
        return None
    now, prev = blocks[0]

    def faster(pair):
        recent, old = pair
        return all(now[i] * old[i] > prev[i] * recent[i] for i in range(2))

    return {
        "blocks": blocks,
        "last": max(dates),
        "clean": not conflict,
        "accelerates": faster(blocks[1]),
        "positive": all(now[i] > blocks[1][0][i] for i in range(2)),
        "both": len(blocks) == 3 and all(map(faster, blocks[1:])),
    }


def gate(books, t, issued):
    firms = {k: v for k, b in books.items() if (v := votes(b, t, issued))}
    earlier = str(date.fromisoformat(issued) - timedelta(days=7))

    def unanimous(field, eligible):
        pool = [v[field] for v in firms.values() if eligible(v)]
        return len(pool) >= 2 and all(pool)

    rules = {
        "P": unanimous("accelerates", lambda v: True),
        "B": unanimous("positive", lambda v: True),
        "C": unanimous("accelerates", lambda v: v["last"] < earlier),
        "D": unanimous("both", lambda v: len(v["blocks"]) == 3),
    }
    return {
        "firms": firms,
        "actions": "".join(k for k, v in rules.items() if v),
        "ready": len(firms) >= 2,
        "clean": unanimous("accelerates", lambda v: v["clean"]),
    }


def prepare(tape, g, s, books):
    pools = [set(g["groups"][key]) for key in ("joint", "market16")]
    states = {}
    moves = defaultdict(dict)
    options = defaultdict(list)
    for i, (t, day, cells) in enumerate(tape):
        v = states[t] = gate(books, t, day)
        if i < 20:
            continue
        u, _, old = tape[i - 1]
        if (
            month(t, -1) != u[:7]
            or old.keys() != cells.keys()
            or cells.keys() != set.union(*pools)
        ):
            raise ValueError("unpaired panel")
        before = states[u]
        down = {k for k in cells if direction(cells[k]["R"]) == -1}
        repeat = {
            k
            for k in down
            if direction(old[k]["R"]) == -1
            and all(2 * len((p - {k}) & down) > len(p - {k}) for p in pools)
        }
        for name in GROUPS:
            keys = sorted(repeat.intersection(g["groups"][name]))
            if len(keys) < 3:
                continue
            k = unique({j: cells[j]["R"] for j in keys})
            action = "P" in v["actions"]
            options[name].append(
                {
                    "origin": t,
                    "city": k,
                    "keys": keys,
                    "pulse": action,
                    "same": action and before["ready"] and "P" not in before["actions"],
                    "lagged": "P" in before["actions"],
                    "ready": v["ready"],
                    "clean": v["clean"],
                }
            )
            if k:
                if direction(-cells[k]["R"] / 2) != 1:
                    raise ValueError("lost coverage")
                moves[t][k] = {
                    "stage": s,
                    "month": g["windows"][i]["reference_month"],
                    "forecast": cells[k]["R"],
                    "weak": True,
                    "score": list(v["firms"]) if v["ready"] else [],
                    "actions": v["actions"],
                }
    return states, moves, options


def calendar(rows, targets, prior):
    if any(
        (r["origin"], r["city"], r["keys"]) != (p["origin"], p["city"], p["keys"])
        for r, p in zip(rows, prior["rows"], strict=True)
    ):
        raise ValueError("different opportunity set")
    result = timing(rows, targets)
    if result["all"] != prior["all"]:
        raise ValueError("different calendar")
    for name, subset in (
        ("missing", [r for r in rows if not r["ready"]]),
        ("quiet", [r for r in rows if r["ready"] and not r["pulse"]]),
        ("clean", [r for r in rows if r["clean"]]),
    ):
        result[name] = timing(subset, targets)["all"]
    return result


def replay(panel, old, cal, parent, data):
    books = {
        k: {r["month"]: (d, r) for d, r in q["reports"].items()}
        for k, q in data.items()
    }
    if any(len(books[k]) != len(q["reports"]) for k, q in data.items()):
        raise ValueError("duplicate sales month")
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        states, moves, options = prepare(tape, g, s, books)
        targets = labels(g["windows"], cal)
        rows = ledger(tape, moves, targets)
        z = out[s] = {"checks": {"independent": False}, "states": states, "timing": {}}
        for group in GROUPS:
            seq = tape if group == "primary" else tape[19:]
            keys = g["groups"][group]
            subset = [r for r in rows if r["city"] in keys]
            q = z[group] = assess(seq, keys, targets, subset, parent[s][group])
            v = z["timing"][group] = calendar(
                options[group], targets, parent[s]["timing"][group]
            )
            if q["all"]["audit"]["P"]["net"] != v["pulse"]["on"][3]:
                raise ValueError("different action score")
    for group in GROUPS:
        rows = [r for z in out.values() for r in z[group]["ledger"]]
        for z in out.values():
            q = z[group]
            q["paired"] = dedup(rows, "P")
            q["other"] = {a: dedup(rows, a) for a in "BCD"}
            z["checks"][group] = passes(q)
    return out
