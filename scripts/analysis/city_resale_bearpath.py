"""Distinguish a retiring veto from new positive information. Deduplicate after scoring."""

from collections import defaultdict
from itertools import pairwise

from .city_direction import direction
from .city_resale_bearexit import settle
from .city_resale_bearorigin import LAYERS
from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_streakjoint import calls
from .city_resale_volpresence import pressure
from .city_resale_whmix import month


def release(before, current, third, market):
    if not (before[0] == current[0] == current[-1] == 1 and before[-1] == -1):
        raise ValueError("not a released veto")
    layer = [LAYERS[i] for i, (a, b) in enumerate(pairwise(before), 1) if a >= 0 > b][
        -1
    ]
    actions = "D"
    if market:
        actions = (
            "P" + ("B" if third == 1 else "") + ("C" if min(current) > 0 else "") + "D"
        )
    return {
        "layer": layer,
        "before": before,
        "current": current,
        "third": third,
        "actions": actions,
    }


def plan(tape, paths, baseline, lag):
    events = {
        (r["origin"], r["city"]): (r["span"], r["counts"])
        for key in GROUPS
        for r in baseline[key]["ledger"]
    }
    out = {t: {} for t, _, _ in tape}
    for i, (t, day, now) in enumerate(tape):
        if i < 20:
            continue
        u, earlier, old = tape[i - 1]
        if earlier >= day:
            raise ValueError("future predecessor")
        for k, r in now.items():
            if (t, k) not in events or min(paths[t, k]["N"], paths[u, k]["N"]) != 1:
                continue
            n, counts = events[t, k]
            v = [paths[u, k][a] for a in LAYERS[:-1]] + [direction(old[k]["R"])]
            w = [paths[t, k][a] for a in LAYERS[:-1]] + [direction(r["R"])]
            third = paths.get((tape[i - 2][0], k), {}).get("N")
            market = all(size >= 3 and min(a, b) * 2 > size for size, a, b in counts)
            out[t][k] = {
                **release(v, w, third, market),
                "span": n,
                "month": month(t, -lag),
            }
    return out


def count(rows):
    return [len(rows), sum(r["net"] for r in rows), sum(r["adverse"] for r in rows)]


def assess(tape, keys, targets, rows, baseline):
    z = {"ledger": rows}
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        seq = tape[i:]
        part = [r for r in rows if r["origin"] >= seq[0][0]]
        v = z[tag] = evaluate(seq, keys, targets, part)
        prev = baseline[tag]
        if any(v["scores"][a] != prev["scores"][a] for a in "JAR"):
            raise ValueError("different comparison")
        v["previous"] = prev["previous"]
        v["audit"] = {a: pressure(part, a, tape[-5][0]) for a in "PBCD"}
        selected = [r for r in part if "P" in r["actions"]]
        v["outside"] = count(
            [r for r in selected if r["origin"][:4] not in ("2019", "2022")]
        )
        v["layers"] = {
            a: count([r for r in selected if r["layer"] == a]) for a in LAYERS[1:]
        }
    return z


def paired(rows):
    grouped = defaultdict(list)
    for r in rows:
        if "P" in r["actions"]:
            grouped[r["month"], r["city"]].append(r)
    first = []
    parts = defaultdict(list)
    matches = []
    for (m, k), v in sorted(grouped.items()):
        batch = sorted(v, key=lambda r: r["issued"])
        a = batch[0]
        first.append(a)
        if len(v) == 2:
            b = batch[1]
            if (
                a["stage"] != "revision"
                or b["stage"] != "initial"
                or month(a["origin"], 1) != b["origin"][:7]
            ):
                raise ValueError("unmatched same-table pair")
            matches.append([m, k, a["net"], b["net"]])
            parts["both"].append(a)
        elif len(v) == 1:
            parts[a["stage"]].append(a)
        else:
            raise ValueError("duplicate issue")
    spaced = []
    last = {}
    for r in sorted(first, key=lambda r: r["issued"]):
        k = r["city"]
        if last.get(k, "") <= month(r["origin"], -6):
            spaced.append(r)
            last[k] = r["origin"][:7]
    return {
        "unique": count(first),
        "spaced": count(spaced),
        "matches": matches,
        "parts": {a: count(parts[a]) for a in ("both", "initial", "revision")},
    }


def passes(z):
    p = z["all"]["audit"]["P"]
    if (
        min(
            p["adverse"],
            p["drop_city"],
            p["drop_six"],
            p["early"],
            p["spaced"],
            z["all"]["outside"][1],
            z["paired"]["unique"][1],
            z["paired"]["spaced"][1],
        )
        <= 0
    ):
        return False
    for tag in ("all", "recent"):
        s = z[tag]["scores"]
        for base in (s["J"], s["R"], z[tag]["previous"]):
            if (
                s["P"]["hits"] <= base["hits"]
                or s["P"]["mae"] > base["mae"]
                or s["P"]["coverage"] < base["coverage"]
            ):
                return False
    return True


def replay(panel, old, cal, parent, paths):
    out = {}
    for stage, g in panel.items():
        tape = calls(g, old[stage], stage, cal)
        moves = plan(tape, paths[stage], parent[stage], 2 if stage == "initial" else 1)
        targets = labels(g["windows"], cal)
        rows = settle(tape, moves, targets, cal)
        z = out[stage] = {"checks": {"independent": False}}
        for group in GROUPS:
            seq = tape if group == "primary" else tape[19:]
            keys = g["groups"][group]
            z[group] = {}
            for tag, long in (("long", True), ("short", False)):
                subset = [
                    {**r, "stage": stage}
                    for r in rows
                    if r["city"] in keys and (r["span"] >= 6) == long
                ]
                z[group][tag] = assess(
                    seq, keys, targets, subset, parent[stage][group][tag]
                )
    for group in GROUPS:
        for tag in ("long", "short"):
            info = paired([r for z in out.values() for r in z[group][tag]["ledger"]])
            for z in out.values():
                z[group][tag]["paired"] = info
                if tag == "long":
                    z["checks"][group] = passes(z[group][tag])
    return out
