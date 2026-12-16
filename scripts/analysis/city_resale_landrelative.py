"""Local order news vs city selection: compare the same pair with roles reversed."""

from collections import Counter, defaultdict
from datetime import date
from math import fsum, prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_landentry import GROUPS, evaluate, labels, ledger
from .city_resale_streakjoint import calls
from .city_resale_tailturn import summarize


def rising(cal, month, issued, city):
    months = [add_months(month, -i) for i in range(6)]
    if not all(m in cal and city in cal[m][1] for m in months):
        return False
    if any(str(cal[m][0]) > issued for m in months):
        raise ValueError("unavailable price")
    return prod(cal[m][1][city] for m in months) > 1000**6


def plan(tape, states, cal, lag):
    moves = {}
    for t, issued, cells in tape:
        state = states[t]
        firms = state["firms"]
        if len(firms) < 2:
            continue
        joint = all(v["both"] for v in firms.values())
        m = add_months(date.fromisoformat(t).replace(day=1), -lag)
        for k, f in cells.items():
            if direction(f["R"]) != -1:
                continue
            local = k in state["local"]
            up = rising(cal, m, issued, k)
            actions = (
                ("P" if joint and local and up else "")
                + ("B" if joint and up else "")
                + ("C" if not joint and local and up else "")
                + ("D" if joint and local else "")
            )
            if actions and direction(-f["R"] / 2) != 1:
                raise ValueError("lost coverage")
            moves.setdefault(t, {})[k] = {
                "actions": actions,
                "joint": joint,
                "local": local,
                "j": direction(f["J"]),
                "forecast": f["R"],
            }
    return moves


def compare(rows):
    by_month = defaultdict(list)
    for r in rows:
        by_month[r["origin"]].append(r)
    past = defaultdict(list)
    nearest, switch = [], []
    for t, batch in sorted(by_month.items()):
        cutoff = str(add_months(date.fromisoformat(t), -6))
        for a in batch:
            if not a["local"]:
                continue
            k = a["city"]
            other = [b for b in batch if not b["local"] and b["j"] == a["j"]]
            if not other:
                continue
            b = min(
                other, key=lambda x: (abs(x["forecast"] - a["forecast"]), x["city"])
            )
            nearest.append([t, k, b["city"], a["net"] - b["net"]])
            pairs = []
            for b in other:
                v = b["city"]
                gap = a["net"] - b["net"]
                past[k, v].append((t, gap))
                for u, rev in reversed(past[v, k]):
                    if u <= cutoff:
                        pairs.append([v, u, (gap + rev) / 2])
                        break
            if pairs:
                switch.append([t, k, pairs, fsum(x[-1] for x in pairs) / len(pairs)])
    return {
        name: {"n": len(data), "edge": fsum(x[-1] for x in data), "rows": data}
        for name, data in (("near", nearest), ("switch", switch))
    }


def scores(seq, keys, targets, rows):
    out = evaluate(seq, keys, targets, rows)
    shrink = []
    for r in rows:
        if "D" in r["actions"]:
            y = targets[r["origin"], r["city"]][0]
            x = r["forecast"]
            shrink.append(abs(y - x / 2) - abs(y - x))
    out["shrink_delta_pp"] = fsum(shrink) / out["n"]
    return out


def report(seq, keys, targets, rows, ref):
    sums = Counter()
    for r in rows:
        if "P" in r["actions"]:
            sums[r["city"]] += r["net"]
    selected = [r for r in rows if r["actions"]]
    result = {
        "audit": {a: summarize(selected, a) for a in "PBCD"},
        "ledger": selected,
        "drop_city": sum(sums.values()) - max([0, *sums.values()]),
        "by_city": dict(sums),
    }
    for tag, i in (("all", 0), ("recent", -70)):
        subset = [r for r in selected if r["origin"] >= seq[i][0]]
        values = result[tag] = scores(seq[i:], keys, targets, subset)
        for a in "JARD":
            if values["scores"][a] != ref[tag]["scores"][a]:
                raise ValueError("different parent")
    for flag, name in ((True, "joint"), (False, "other")):
        pool = [r for r in rows if r["joint"] == flag]
        result[name] = compare(pool)
        if "北京" in keys:
            result[name + "_exclude"] = compare(
                [r for r in pool if r["city"] != "北京"]
            )
    return result


def replay(g, stage, cal, parent, orders):
    tape = calls(g, parent, stage, cal)
    targets = labels(g["windows"], cal)
    result = {"checks": {"independent": False}}
    for mode in ("0", "clean", "7"):
        moves = plan(tape, orders[mode]["states"], cal, 2 if stage == "initial" else 1)
        rows = ledger(tape, moves, targets)
        result[mode] = {}
        for key in GROUPS:
            names = g["groups"][key]
            seq = tape if key == "primary" else tape[19:]
            subset = [
                r for r in rows if r["city"] in names and r["origin"] >= seq[0][0]
            ]
            result[mode][key] = report(
                seq, names, targets, subset, orders[mode]["groups"][key]
            )
    for key in GROUPS:
        main = result["0"][key]
        audit = main["audit"]["P"]
        good = (
            min(
                main["drop_city"], audit["spaced"], audit["adverse"], audit["drop_year"]
            )
            > 0
        )
        for mode in ("clean", "7"):
            good &= result[mode][key]["audit"]["P"]["net"] > 0
        for tag in ("all", "recent"):
            s = main[tag]["scores"]
            for a in "JR":
                good &= (
                    s["P"]["hits"] > s[a]["hits"]
                    and s["P"]["mae"] <= s[a]["mae"]
                    and s["P"]["coverage"] >= s[a]["coverage"]
                )
        result["checks"][key] = good
    return result
