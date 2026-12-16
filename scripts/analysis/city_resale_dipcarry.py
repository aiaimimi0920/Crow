"""Same table, new target. Control for the selected calendar with non-turning peers."""

from collections import Counter
from datetime import date
from itertools import pairwise
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_dipbalance import KNOWN
from .city_resale_dipquant import counts
from .city_resale_landentry import GROUPS, evaluate, labels, ledger
from .city_resale_streakjoint import calls
from .city_resale_volpresence import pressure, qualifies
from .city_resale_whmix import month


def neighbor(cells, k, peers):
    if not peers:
        return None
    return min(peers, key=lambda j: (abs(cells[k]["R"] - cells[j]["R"]), j))


def select(tape, groups, cal, parent):
    events = {
        (r["origin"], r["city"]): "P" in r["actions"]
        for g in GROUPS
        for r in parent[g]["ledger"]
    }
    moves = {}
    for i, (t, day, cells) in enumerate(tape):
        m = add_months(date.fromisoformat(t).replace(day=1), -1)
        if str(cal[m][0]) != day:
            raise ValueError("not first release")
        v = cal[m][1]
        members = {k: g for g in GROUPS if g == "primary" or i >= 19 for k in groups[g]}
        pool = {
            k
            for k in members
            if cells[k]["R"] < 0 and v[k] <= 998 and (t, k) not in events
        }
        batch = {}
        for k, g in members.items():
            if (t, k) not in events:
                continue
            if cells[k]["R"] >= 0 or v[k] > 998:
                raise ValueError("changed candidate")
            primary = events[t, k]
            peers = {j for j in pool if members[j] == g} if primary else set()
            best = neighbor(cells, k, peers)
            batch[k] = {
                "actions": "PB" if primary else "B",
                "group": g,
                "nearest": best,
                "cross": neighbor(cells, k, pool) if primary else None,
                "source": t,
            }
            for j in sorted(peers):
                row = batch.setdefault(j, {"actions": "C", "group": g, "source": t})
                if j == best:
                    row["actions"] = "CD"
        moves[t] = batch
    return moves


def carry(first, revision, moves):
    out = {}
    for (t, day, _), (u, issued, cells) in zip(revision[:-1], first[1:], strict=True):
        if month(t, 1) != u[:7] or day >= issued or issued != u:
            raise ValueError("not consecutive releases")
        out[u] = {k: r for k, r in moves[t].items() if cells[k]["R"] < 0}
    return out


def overlaps(rows, initial, cal, targets):
    if any(t != day for t, day, _ in initial):
        raise ValueError("next origin requires initial edition")
    following = {t: u[0] for (t, _, _), u in pairwise(initial)}
    issued = {t: cells for t, _, cells in initial}
    details = []
    for r in rows:
        if "P" not in r["actions"]:
            continue
        t, k = r["origin"], r["city"]
        u = following.get(t)
        info = {"origin": t, "city": k, "next": u}
        if u:
            m = date.fromisoformat(t).replace(day=1)
            v = [cal[add_months(m, i)][1][k] for i in range(1, 8)]
            a, b = direction(prod(v[:-1]) - 1000**6), direction(prod(v[1:]) - 1000**6)
            if a != r["net"] or b != direction(targets[u, k][0]):
                raise ValueError("changed shifted target")
            info.update(
                kept=issued[u][k]["R"] < 0,
                ticks=v,
                first=a,
                second=b,
                shared=direction(prod(2 * x - 1 for x in v[1:-1]) - 2000**5),
            )
        details.append(info)
    available = [v for v in details if v["next"]]
    return {
        "details": details,
        "missing": len(details) - len(available),
        "not_down": sum(not r["kept"] for r in available),
        "pairs": dict(
            Counter(
                ("+" if r["first"] > 0 else "-") + ("+" if r["second"] > 0 else "-")
                for r in available
            )
        ),
        "shared": sum(r["shared"] for r in available),
    }


def comparison(rows, targets, name):
    pairs = []
    for r in rows:
        if "P" in r["actions"] and r[name]:
            other = direction(targets[r["origin"], r[name]][0])
            pairs.append([r["origin"], r["city"], r[name], r["net"], other])
    return {
        "pairs": pairs,
        "unmatched": sum("P" in r["actions"] for r in rows) - len(pairs),
        "own": sum(x[3] for x in pairs),
        "other": sum(x[4] for x in pairs),
    }


def summarize(rows, last):
    return {
        "audit": {a: pressure(rows, a, last) for a in "PBCD"},
        "outside": counts(
            [
                r
                for r in rows
                if "P" in r["actions"]
                and not any(
                    month(r["origin"], -5) <= t <= month(r["origin"], 5) for t in KNOWN
                )
            ]
        ),
    }


def study(stage, tape, g, cal, moves, parent, initial):
    targets = labels(g["windows"], cal)
    entries = ledger(tape, moves, targets)
    out = {"checks": {"independent": False}}
    for key in (*GROUPS, "pooled"):
        rows = [r for r in entries if key in (r["group"], "pooled")]
        z = out[key] = summarize(rows, tape[-5][0])
        if stage == "revision":
            z["comparisons"] = {
                a: comparison(rows, targets, a) for a in ("nearest", "cross")
            }
            z["overlap"] = overlaps(rows, initial, cal, targets)
        if key == "pooled":
            continue
        z["ledger"] = rows
        for tag, i in (("all", 0 if key == "primary" else 19), ("recent", -70)):
            subset = [r for r in rows if r["origin"] >= tape[i][0]]
            r = z[tag] = evaluate(tape[i:], g["groups"][key], targets, subset)
            keep = "JARP" if stage == "revision" else "JAR"
            if any(r["scores"][a] != parent[key][tag]["scores"][a] for a in keep):
                raise ValueError("changed reference scores")
        good = qualifies(z, "P") and z["outside"]["net"] > 0
        if stage == "revision":
            match = z["comparisons"]["nearest"]
            good &= match["own"] > match["other"]
        out["checks"][key] = good
    return out


def replay(panel, old, cal, parent):
    tapes = {s: calls(g, old[s], s, cal) for s, g in panel.items()}
    revised = tapes["revision"]
    moves = select(revised, panel["revision"]["groups"], cal, parent["revision"])
    next_moves = carry(tapes["initial"], revised, moves)
    result = {
        s: study(
            s,
            tapes[s],
            g,
            cal,
            moves if s == "revision" else next_moves,
            parent[s],
            tapes["initial"],
        )
        for s, g in panel.items()
    }
    for key in GROUPS:
        details = result["revision"][key]["overlap"]["details"]
        expected = {(q["next"], q["city"]) for q in details if q.get("kept")}
        actual = {
            (q["origin"], q["city"])
            for q in result["initial"][key]["ledger"]
            if "P" in q["actions"]
        }
        if expected != actual:
            raise ValueError("next-origin diagnostics disagree with actual actions")
    return result
