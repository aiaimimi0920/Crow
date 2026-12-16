"""Concurrent base reversals, positive overrides and common-calendar comparisons."""

from collections import defaultdict
from math import fsum

from .city_direction import direction
from .city_resale_bearpath import count, paired
from .city_resale_bullrelease import passes
from .city_resale_landentry import GROUPS, evaluate, labels, ledger
from .city_resale_streakjoint import calls
from .city_resale_volpresence import pressure
from .city_resale_whmix import month


def actions(votes):
    n = sum(size for size, _ in votes)
    yes = sum(y for _, y in votes)
    return (
        ("P" if all(2 * y > size for size, y in votes) else "")
        + ("B" if 2 * yes > n else "")
        + "C"
        + ("D" if all(size and not y for size, y in votes) else "")
    )


def prepare(tape, g, stage, paths, parent):
    pools = [set(g["groups"][j]) for j in ("joint", "market16")]
    prior = {
        (r["origin"], r["city"]): r
        for group in GROUPS
        for name in ("long", "short")
        for r in parent[group][name]["ledger"]
        if r["kind"] == "C"
    }
    out = {}
    flows = []
    for i in range(20, len(tape)):
        u, before, old = tape[i - 1]
        t, issued, now = tape[i]
        if (
            before >= issued
            or month(t, -1) != u[:7]
            or old.keys() != now.keys()
            or now.keys() != set.union(*pools)
        ):
            raise ValueError("incomplete paired panel")
        turns = {k for k in now if paths[u, k]["N"] > 0 > paths[t, k]["N"]}
        candidates = {k for k in turns if direction(old[k]["R"]) == 1}
        kept = {k for k in candidates if direction(now[k]["R"]) == 1}
        out[t] = {}
        for k in sorted(turns):
            d = direction(now[k]["R"])
            flow = (
                "omitted"
                if k not in candidates
                else {1: "kept", -1: "down", 0: "zero"}[d]
            )
            flows.append([t, k, flow])
            if flow != "down":
                continue
            r = prior.pop((t, k))
            if r["issued"] != issued or r["forecast"] != now[k]["R"]:
                raise ValueError("changed first decline")
            if not r["strong"]:
                continue
            votes = []
            for pool in pools:
                others = (pool & candidates) - {k}
                votes.append([len(others), len(others & kept)])
            out[t][k] = {
                "stage": stage,
                "span": r["span"],
                "month": r["month"],
                "votes": votes,
                "actions": actions(votes),
            }
    if prior:
        raise ValueError("missing earlier shifts")
    return out, flows


def calendar(groups, by_span):
    tabs = []
    for z in groups:
        table = defaultdict(list)
        for r in z:
            key = (r["origin"], r["span"] >= 6 if by_span else None)
            table[key].append(r)
        tabs.append(table)
    common = tabs[0].keys() & tabs[1].keys()
    rows = [[t, b, *(count(tab[t, b]) for tab in tabs)] for t, b in sorted(common)]
    scores = []
    for tab in tabs:
        scores.append(
            {
                "inside": count([r for key in common for r in tab[key]]),
                "outside": count([r for key in tab.keys() - common for r in tab[key]]),
                "mean": fsum(
                    sum(r["net"] for r in tab[key]) / len(tab[key]) for key in common
                )
                / len(common)
                if common
                else None,
            }
        )
    return {"rows": rows, "scores": scores}


def dedup(rows, a):
    return paired([{**r, "actions": "P"} for r in rows if a in r["actions"]])


def assess(seq, keys, targets, rows, baseline, flows):
    out = {
        "ledger": rows,
        "flows": [
            [t, k, f, direction(targets[t, k][0])] for t, k, f in flows if k in keys
        ],
    }
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        batch = seq[i:]
        part = [r for r in rows if r["origin"] >= batch[0][0]]
        v = out[tag] = evaluate(batch, keys, targets, part)
        prior = baseline[tag]
        if any(v["scores"][a] != prior["scores"][a] for a in "JAR"):
            raise ValueError("different comparison")
        v["previous"] = prior["previous"]
        v["audit"] = {a: pressure(part, a, seq[-5][0]) for a in "PBCD"}
        v["routing"] = {}
        for name in ("omitted", "kept", "down", "zero"):
            ys = [y for t, k, f, y in out["flows"] if f == name and t >= batch[0][0]]
            v["routing"][name] = [len(ys), ys.count(1), ys.count(-1)]
    return out


def replay(panel, old, cal, parent, paths):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        moves, flows = prepare(tape, g, s, paths[s], parent[s])
        targets = labels(g["windows"], cal)
        rows = ledger(tape, moves, targets)
        z = out[s] = {"checks": {"independent": False}}
        for group in GROUPS:
            seq = tape if group == "primary" else tape[19:]
            keys = g["groups"][group]
            z[group] = assess(
                seq,
                keys,
                targets,
                [r for r in rows if r["city"] in keys],
                parent[s][group]["long"],
                flows,
            )
        external = [z[group]["ledger"] for group in GROUPS[1:]]
        z["calendar"] = calendar(external, False)
        z["matched"] = calendar(external, True)
    for group in GROUPS:
        rows = [r for z in out.values() for r in z[group]["ledger"]]
        for z in out.values():
            z[group]["paired"] = dedup(rows, "P")
            z[group]["all_paired"] = dedup(rows, "C")
            z["checks"][group] = passes(z[group])
    return out
