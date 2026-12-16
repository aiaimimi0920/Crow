"""Compare three equally sized, mutually exclusive training panels per target city."""

from collections import defaultdict
from decimal import Decimal
from math import fsum

from .city_resale_bullmix import dedup
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_turnfern import accept, plan, score, settle


def panels(groups):
    main = sorted(groups["other48"])
    names = {str(i): main[i::3] for i in range(3)}
    names["simple"] = sorted(groups["market16"])
    if (
        any(len(v) != 16 for v in names.values())
        or len(set.union(*(set(v) for v in names.values()))) != 64
    ):
        raise ValueError("not four independent folds")
    return names


def majority(probs):
    return sum(Decimal(str(p)) for p in probs) > Decimal(len(probs)) / 2


def pool(entries):
    if len(entries) != 3:
        raise ValueError("need three external folds")
    if any(v["p"] is None for v in entries.values()):
        return None, ""
    scores = [
        [[r["p"][i][j] for r in entries.values()] for j in range(3)] for i in (0, 1)
    ]
    p = [[fsum(q) / 3 for q in group] for group in scores]
    all_bad = min(scores[0][-1]) > 0.5
    actions = (
        ("P" if all_bad else "")
        + ("B" if majority(scores[0][-1]) else "")
        + ("C" if all_bad else "")
        + ("D" if min(scores[1][-1]) > 0.5 else "")
    )
    return p, actions


def separate(group, row):
    if group == "primary":
        row["control"] = row["folds"].pop("simple")
    row["p"], row["actions"] = pool(row["folds"])


def prepare(tape, g, s, cal, folds, parent):
    combined = {}
    for name, donors in folds.items():
        targets = [k for group in GROUPS for k in g["groups"][group] if k not in donors]
        for r in plan(tape, g, s, donors, targets, cal):
            t, k = r["origin"], r["city"]
            record = {
                a: r[a]
                for a in ("origin", "city", "issued", "month", "stage", "R", "h")
            }
            row = combined.setdefault((t, k), {**record, "folds": {}})
            if name in row["folds"] or any(row[a] != b for a, b in record.items()):
                raise ValueError("unmatched turn")
            row["folds"][name] = {a: r[a] for a in ("months", "last", "p")}
    out = {}
    for group in GROUPS:
        batch = out[group] = []
        for base in parent[group]["ledger"]:
            r = combined.pop((base["origin"], base["city"]))
            if (
                "simple" in r["folds"]
                and group == "other48"
                and r["folds"]["simple"]["p"] != base["p"]
            ):
                raise ValueError("different simplified fit")
            r["original"] = base["p"]
            separate(group, r)
            batch.append(r)
    if combined:
        raise ValueError("unexpected turns")
    return out


def impact(rows):
    return [len(rows), sum(r["net"] for r in rows), sum(r["adverse"] for r in rows)]


def compare(rows):
    usable = [r for r in rows if r["p"] and r["original"]]
    by_month = defaultdict(list)
    by_vote = defaultdict(list)
    models = defaultdict(list)
    matched = defaultdict(list)
    for r in usable:
        probs = {k: v["p"][0][2] for k, v in r["folds"].items()}
        by_vote[str(sum(x > 0.5 for x in probs.values()))].append(r)
        flags = {k: v > 0.5 for k, v in probs.items()}
        if "control" in r and r["control"]["p"]:
            flags["control"] = r["control"]["p"][0][2] > 0.5
        flags.update(
            original=r["original"][0][2] > 0.5,
            mean="B" in r["actions"],
            unanimous="P" in r["actions"],
        )
        if "simple" in probs:
            main = [v for k, v in probs.items() if k != "simple"]
            flags["full_mean"] = majority(main)
        for k, v in probs.items():
            if k != "simple" and v > 0.5:
                models["full_pooled"].append(r)
        for k, flag in flags.items():
            matched[k].append(r)
            if flag:
                models[k].append(r)
        by_month[r["origin"]].append(r)
    months = []
    for t, batch in sorted(by_month.items()):
        full = [
            r
            for r in batch
            for k, v in r["folds"].items()
            if k != "simple" and v["p"][0][-1] > 0.5
        ]
        old = [r for r in batch if r["original"][0][-1] > 0.5]
        now = [r for r in batch if "P" in r["actions"]]
        months.append([t, len(batch), impact(full), impact(old), impact(now)])
    return {
        "n": len(usable),
        "votes": {str(n): impact(by_vote[str(n)]) for n in range(4)},
        "models": {k: [len(data), *impact(models[k])] for k, data in matched.items()},
        "full_pooled": impact(models["full_pooled"]),
        "months": months,
    }


def crowded(rows, arm):
    batches = defaultdict(list)
    for r in rows:
        if arm in r["actions"]:
            batches[r["origin"]].append(r)
    if not batches:
        return None
    t = min(batches, key=lambda t: (-len(batches[t]), t))
    return [
        t,
        impact(batches[t]),
        impact([r for u, v in batches.items() if u != t for r in v]),
    ]


def replay(panel, old, cal, parent, reference):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        folds = panels(g["groups"])
        groups = prepare(tape, g, s, cal, folds, parent[s])
        targets = labels(g["windows"], cal)
        z = out[s] = {"checks": {"independent": False}, "folds": folds}
        for group, rows in groups.items():
            settle(rows, targets, cal)
            keys = g["groups"][group]
            seq = tape if group == "primary" else tape[19:]
            q = z[group] = score(seq, keys, targets, rows, parent[s][group])
            for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
                part = [r for r in rows if r["origin"] >= seq[i][0]]
                q[tag]["previous"] = reference[s][group][tag]["scores"]["P"]
                q[tag]["comparison"] = compare(part)
                q[tag]["crowded"] = {a: crowded(part, a) for a in "PB"}
    for group in GROUPS:
        rows = [r for z in out.values() for r in z[group]["ledger"]]
        for z in out.values():
            q = z[group]
            q["paired"] = dedup(rows, "P")
            q["mean"] = dedup(rows, "B")
            for a in "PCD":
                z["checks"][group + "_" + a] = accept(q, a)
    return out
