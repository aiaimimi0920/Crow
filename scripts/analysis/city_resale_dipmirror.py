"""Symmetry check for first upward reversals; prior actions cannot vote."""

from collections import Counter
from datetime import date
from math import fsum, prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_dipbalance import KNOWN, flips
from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_streakjoint import calls
from .city_resale_whmix import month

ARMS = "SMFHQZ"


def decide(h, tick, net, n):
    accepted = n > 0 and all(h * x <= 0 for x in net)
    if h == -1 and tick <= 998 and accepted:
        return "SF"
    if h != 1:
        return ""
    if tick >= 1002:
        return "SMH" if accepted else "HZ" if not n else "H"
    return "Q" if tick == 1001 and accepted else ""


def plan(ballots, tickmap):
    for group in ballots:
        for k, h in group.items():
            net = [sum(v for j, v in pool.items() if j != k) for pool in ballots]
            n = sum(len(v) for v in ballots) - 1
            actions = decide(h, tickmap[k], net, n)
            if actions:
                yield (
                    k,
                    {
                        "actions": actions,
                        "h": h,
                        "votes": net,
                        "active": n,
                        "tick": tickmap[k],
                    },
                )


def settle(t, k, r, f, y, cal):
    h = r["h"]
    if direction(f) != h or direction(-f / 2) != -h:
        raise ValueError("coverage changed")
    m = date.fromisoformat(t).replace(day=1)
    ticks = [cal[add_months(m, i)][1][k] for i in range(1, 7)]
    trimmed = ticks.copy()
    trimmed.remove(min(ticks) if h == 1 else max(ticks))
    return {
        **r,
        "origin": t,
        "city": k,
        "forecast": f,
        "net": -h * direction(y),
        "adverse": -h * direction(prod(2 * v + h for v in ticks) - 2000**6),
        "delete": -h * direction(prod(trimmed) - 1000**5),
        "delta": abs(y + f / 2) - abs(y - f),
    }


def audit(rows, calendar):
    cities, months = Counter(), Counter()
    for r in rows:
        months[r["origin"]] += r["net"]
        cities[r["city"]] += r["net"]
    net = sum(months.values())
    monthly = [months[t] for t in calendar]
    outside = [
        r
        for r in rows
        if not any(month(r["origin"], -5) <= t <= month(r["origin"], 5) for t in KNOWN)
    ]

    def drop(width):
        return net - max(
            [0] + [sum(monthly[i : i + width]) for i in range(len(monthly) - width + 1)]
        )

    return {
        "actions": len(rows),
        "months": len(months),
        "net": net,
        "adverse": sum(r["adverse"] for r in rows),
        "delete": sum(r["delete"] for r in rows),
        "drop_city": net - max([0, *cities.values()]),
        "drop_six": drop(6),
        "drop_24": drop(24),
        "outside": [len(outside), sum(r["net"] for r in outside)],
        "phases": [sum(monthly[i::6]) for i in range(6)],
    }


def report(tape, keys, targets, rows, baseline):
    selected = [r for r in rows if r["city"] in keys]
    z = {"ledger": selected}
    for tag, i in (("all", 0), ("recent", -70)):
        seq = tape[i:]
        scores = evaluate(seq, keys, targets, [])["scores"]
        ref = baseline[tag]["scores"]
        if any(scores[a] != ref[a] for a in "JAR"):
            raise ValueError("different comparison")
        s = {a: scores[a] for a in "JAR"}
        details = {}
        n = len(seq) * len(keys)
        for a in ARMS:
            subset = [
                r for r in selected if a in r["actions"] and r["origin"] >= seq[0][0]
            ]
            q = details[a] = audit(subset, [t for t, _, _ in seq])
            s[a] = {
                "hits": s["R"]["hits"] + q["net"],
                "coverage": s["R"]["coverage"],
                "mae": s["R"]["mae"] + fsum(r["delta"] for r in subset) / n,
            }
        if s["F"] != ref["P"]:
            raise ValueError("different first-down strategy")
        z[tag] = {"scores": s, "n": n, "audit": details}
    return z


def passes(z):
    for a in "SMF":
        q = z["all"]["audit"][a]
        if (
            min(
                q["adverse"],
                q["delete"],
                q["drop_city"],
                q["drop_six"],
                q["drop_24"],
                q["outside"][1],
                *q["phases"],
            )
            <= 0
        ):
            return False
        for tag in ("all", "recent"):
            s = z[tag]["scores"]
            for b in "JR" if a == "S" else "R":
                if (
                    s[a]["hits"] <= s[b]["hits"]
                    or s[a]["mae"] > s[b]["mae"]
                    or s[a]["coverage"] < s[b]["coverage"]
                ):
                    return False
    return True


def replay(panel, old, cal, parent):
    tapes = {s: calls(g, old[s], s, cal) for s, g in panel.items()}
    last = ""
    for first, second in zip(tapes["initial"], tapes["revision"], strict=True):
        if first[0] != second[0] or not last < first[1] < second[1]:
            raise ValueError("misordered issues")
        last = second[1]
    pools = [set(panel["initial"]["groups"][k]) for k in ("joint", "market16")]
    ballots = flips(tapes, pools)
    out = {}
    for s, g in panel.items():
        result = out[s] = {"checks": {"independent": False}}
        tape = tapes[s]
        targets = labels(g["windows"], cal)
        rows = []
        for t, _, cities in tape:
            m = add_months(
                date.fromisoformat(t).replace(day=1), -2 if s == "initial" else -1
            )
            for k, r in plan(ballots.get((s, t), []), cal[m][1]):
                rows.append(settle(t, k, r, cities[k]["R"], targets[t, k][0], cal))
        for key in GROUPS:
            seq = tape if key == "primary" else tape[19:]
            z = result[key] = report(
                seq, g["groups"][key], targets, rows, parent[s][key]
            )
            result["checks"][key] = passes(z)
    return out
