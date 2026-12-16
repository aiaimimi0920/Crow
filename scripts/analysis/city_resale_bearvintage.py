"""Same-edition down runs and fixed donor cohorts, never conditioned on survival."""

from collections import Counter
from math import prod

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_landentry import GROUPS, evaluate, labels, ledger
from .city_resale_streakjoint import calls
from .city_resale_volpresence import pressure
from .city_resale_whmix import month


def durations(tape):
    spans = {}
    prior = {}
    prev = None
    for t, _, cells in tape:
        if prev and month(t, -1) != prev[:7]:
            raise ValueError("non-consecutive monthly issues")
        prior = {
            k: prior.get(k, 0) + 1 for k, v in cells.items() if direction(v["R"]) < 0
        }
        spans[t] = prior
        prev = t
    return spans


def vote(k, n, pools, past, up, today):
    matched = []
    total = []
    for group in pools:
        pool = (past.keys() & group) - {k}
        like = {j for j in pool if (past[j] >= 6) == (n >= 6)}
        matched.append([len(like), len(like & up), len(like & today)])
        total.append([len(pool), len(pool & up)])

    def yes(data, i):
        return all(v[0] >= 3 and 2 * v[i] > v[0] for v in data)

    act = yes(matched, 1)
    return {
        "matched": matched,
        "total": total,
        "actions": ("P" if act else "")
        + ("B" if yes(matched, 2) else "")
        + ("C" if act and k in up else "")
        + ("D" if yes(total, 1) else ""),
    }


def decisions(tape, g, cal, lag):
    pools = [set(g["groups"][j]) for j in ("joint", "market16")]
    members = set.union(*pools)
    if len(members) != 68 or pools[0] & pools[1]:
        raise ValueError("bad voter panels")
    spans = durations(tape)
    out = {}
    for i, (t, day, cells) in enumerate(tape):
        months = history(cal, g["windows"][i], lag)
        ticks = {k: prod(cal[m][1][k] for m in months) for k in cells}
        up = {k for k, x in ticks.items() if x > 1000**3}
        today = {k for k, v in cells.items() if v["R"] > 0}
        complete = i >= 3 and cells.keys() == members == tape[i - 3][2].keys()
        if complete:
            u, early, _ = tape[i - 3]
            if any(not early < str(cal[m][0]) <= day for m in months):
                raise ValueError("mismatched arrivals")
        rows = out[t] = {}
        for k, n in spans[t].items():
            if direction(-cells[k]["R"] / 2) != 1:
                raise ValueError("lost coverage")
            q = vote(k, n, pools, spans[u], up, today) if complete else {"actions": ""}
            rows[k] = {**q, "span": n, "quarter": ticks[k], "forecast": cells[k]["R"]}
    return out


def concentration(rows, last):
    up = [r for r in rows if r["net"] > 0]
    by_month = Counter(r["origin"][:7] for r in up)
    windows = Counter()
    for r in up:
        for i in range(6):
            windows[month(r["origin"], -i)] += 1
    return {
        "n": len(rows),
        "up": len(up),
        "robust": sum(r["adverse"] > 0 for r in up),
        "cities": len({r["city"] for r in up}),
        "months": dict(by_month),
        "outside_six": len(up) - max(windows.values(), default=0),
        "outside_2015": sum(not r["origin"].startswith("2015") for r in up),
        "early": sum(r["origin"] < last for r in up),
    }


def assess(tape, members, targets, rows, baseline):
    last = tape[-5][0]
    result = {"ledger": rows}
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        seq = tape[i:]
        selected = [r for r in rows if r["origin"] >= seq[0][0]]
        q = result[tag] = evaluate(seq, members, targets, selected)
        prior = baseline[tag]["scores"]
        if any(
            q["scores"][a][j] != prior[a][j]
            for a in "JAR"
            for j in ("hits", "coverage", "mae")
        ):
            raise ValueError("changed reference scores")
        q["previous"] = prior["P"]
        q["always_down"] = sum(targets[t, k][0] < 0 for t, _, _ in seq for k in members)
        q["strata"] = {}
        for name, flag in (("short", False), ("long", True)):
            batch = [r for r in selected if (r["span"] >= 6) == flag]
            z = q["strata"][name] = concentration(batch, last)
            z["audit"] = {a: pressure(batch, a, last) for a in "PBCD"}
        q["audit"] = {a: pressure(selected, a, last) for a in "PBCD"}
        q["no_2015"] = sum(
            r["net"]
            for r in selected
            if "P" in r["actions"] and not r["origin"].startswith("2015")
        )
    return result


def qualifies(result):
    v = result["all"]["audit"]["P"]
    if (
        min(
            v["adverse"],
            v["drop_six"],
            v["drop_city"],
            v["early"],
            result["all"]["no_2015"],
        )
        <= 0
    ):
        return False
    for tag in ("all", "recent"):
        q = result[tag]
        s = q["scores"]
        for base in (s["J"], s["R"], q["previous"]):
            if (
                s["P"]["hits"] <= base["hits"]
                or s["P"]["mae"] > base["mae"]
                or s["P"]["coverage"] < base["coverage"]
            ):
                return False
    return True


def replay(panel, old, cal, parent):
    out = {}
    for stage, g in panel.items():
        tape = calls(g, old[stage], stage, cal)
        moves = decisions(tape, g, cal, 2 if stage == "initial" else 1)
        targets = labels(g["windows"], cal)
        rows = ledger(tape, moves, targets)
        r = out[stage] = {"checks": {"independent": False}}
        for group in GROUPS:
            seq = tape if group == "primary" else tape[19:]
            members = g["groups"][group]
            z = r[group] = assess(
                seq,
                members,
                targets,
                [x for x in rows if x["city"] in members],
                parent[stage][group],
            )
            r["checks"][group] = qualifies(z)
    return out
