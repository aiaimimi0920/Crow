"""Before the newest print: do locally strong homes and weak developer stocks diverge?"""

from math import prod

from .city_direction import direction
from .city_resale_bearpath import count
from .city_resale_bearrelay import matching
from .city_resale_bullmix import dedup
from .city_resale_bullrelease import passes
from .city_resale_flatfill import history
from .city_resale_landentry import GROUPS, evaluate, labels, ledger
from .city_resale_streakjoint import calls
from .city_resale_volpresence import pressure
from .city_resale_whmix import month


def actions(strong, peer):
    if peer is None:
        return ""
    return (
        ("P" if strong and peer < 0 else "")
        + ("B" if strong and peer > 0 else "")
        + ("C" if strong else "")
        + ("D" if peer < 0 else "")
    )


def prepare(tape, g, s, cal, quotes):
    pools = [set(g["groups"][a]) for a in ("joint", "market16")]
    moves = {}
    lag = 2 if s == "initial" else 1
    for i in range(20, len(tape)):
        u, before, old = tape[i - 1]
        t, issued, now = tape[i]
        q = quotes[t]
        if (
            q["interval"] != [before, issued]
            or before >= issued
            or month(t, -1) != u[:7]
            or old.keys() != now.keys()
            or now.keys() != set.union(*pools)
        ):
            raise ValueError("unpaired panels")
        if any(not before <= d < issued for d in q["sessions"]):
            raise ValueError("unavailable sessions")
        periods = history(cal, g["windows"][i - 1], lag)
        levels = {k: prod(cal[d][1][k] for d in periods) for k in now}
        down = {k for k in now if direction(now[k]["R"]) < 0}
        rows = moves[t] = {}
        for k in sorted(down):
            if not direction(old[k]["R"]):
                continue
            counts = []
            for pool in pools:
                others = pool - {k}
                counts.append(
                    [
                        len(others),
                        len(others & down),
                        sum(levels[j] < levels[k] for j in others),
                    ]
                )
            if any(2 * a <= n for n, a, b in counts):
                continue
            if direction(-now[k]["R"] / 2) != 1:
                raise ValueError("lost coverage")
            strong = all(2 * b > n for n, a, b in counts)
            peer = q["votes"][k][1] if k in q["votes"] else None
            rows[k] = {
                "month": g["windows"][i]["reference_month"],
                "stage": s,
                "layer": "first" if old[k]["R"] > 0 else "repeat",
                "strong": strong,
                "counts": counts,
                "quarter": levels[k],
                "peer": peer,
                "actions": actions(strong, peer),
            }
    return moves


def select(rows):
    v = [r for r in rows if "C" in r["actions"]]
    q = matching(v)
    q["eligible"] = len(v)
    q["choices"] = sum(n < m for _, n, m, *_ in q["by_month"])
    return q


def assess(seq, keys, targets, rows, baseline):
    out = {"ledger": rows}
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        batch = seq[i:]
        part = [r for r in rows if r["origin"] >= batch[0][0]]
        v = out[tag] = evaluate(batch, keys, targets, part)
        prior = baseline[tag]
        if any(v["scores"][a] != prior["scores"][a] for a in "JAR"):
            raise ValueError("different comparison")
        v["previous"] = prior["previous"]
        v["audit"] = {a: pressure(part, a, seq[-5][0]) for a in "PBCD"}
        v["selection"] = select(part)
        v["all_strong"] = count([r for r in part if r["strong"]])
        v["quoted"] = count([r for r in part if r["peer"] is not None])
    return out


def replay(panel, old, cal, parent):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        moves = prepare(tape, g, s, cal, parent[s]["quotes"])
        targets = labels(g["windows"], cal)
        rows = ledger(tape, moves, targets)
        z = out[s] = {"checks": {"independent": False}}
        for group in GROUPS:
            seq = tape if group == "primary" else tape[19:]
            keys = g["groups"][group]
            z[group] = {}
            for layer in ("first", "repeat"):
                data = [r for r in rows if r["city"] in keys and r["layer"] == layer]
                z[group][layer] = assess(seq, keys, targets, data, parent[s][group])
        z["joint"] = {
            tag: select([r for r in rows if r["layer"] == tag])
            for tag in ("first", "repeat")
        }
    for layer in ("first", "repeat"):
        total = []
        for group in GROUPS:
            rows = [r for z in out.values() for r in z[group][layer]["ledger"]]
            total.extend(rows)
            for z in out.values():
                q = z[group][layer]
                q["paired"] = dedup(rows, "P")
                q["other"] = {a: dedup(rows, a) for a in "BCD"}
                if layer == "first":
                    z["checks"][group] = passes(q) and all(
                        q[tag]["scores"]["P"]["hits"] > q[tag]["scores"]["C"]["hits"]
                        for tag in ("all", "recent")
                    )
        for z in out.values():
            z["joint"][layer]["paired"] = dedup(total, "P")
    return out
