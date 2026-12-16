"""Stack prequential donor probabilities with a contemporaneous price percentile."""

from collections import defaultdict
from math import fsum, prod
from statistics import mean

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_fernjack import mature, samples
from .city_resale_flatfill import history
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_turnfern import Learner, accept, plan, score, settle
from .city_resale_whmix import month


def percentile(k, d, prices, donors):
    differences = [d * (prices[j] - prices[k]) for j in donors if j != k]
    if not differences:
        raise ValueError("no price peers")
    return mean((x > 0) + 0.5 * (x == 0) for x in differences)


def fit(records):
    if len(records) < 12:
        return None
    weights = []
    for i in range(2):
        cross = fsum(
            mean((u - p[i]) * (y[i] - p[i]) for p, u, y in batch) for batch in records
        )
        norm = fsum(mean((u - p[i]) ** 2 for p, u, y in batch) for batch in records)
        weights.append(max(0.0, min(1.0, cross / norm)) if norm else 0.0)
    return weights


def forecast(base, u, weights):
    if base is None or weights is None:
        return None, ""
    p = [
        [x[2], u, round(x[2] + w * (u - x[2]), 12)]
        for x, w in zip(base, weights, strict=True)
    ]
    flags = "".join(
        a
        for a, v in zip("PBCD", (p[0][2], p[0][0], p[0][2], p[1][2]), strict=True)
        if v > 0.5
    )
    return p, flags


def stack(tape, g, s, donors, keys, cal):
    rows = plan(tape, g, s, donors, keys, cal)
    batches = defaultdict(list)
    for r in rows:
        batches[r["origin"]].append(r)
    source = samples(tape, g, s, donors, cal)
    learner = Learner()
    issued = {}
    train = []
    trace = []
    last = None
    for i, (t, day, cells) in enumerate(tape[20:], 20):
        w = g["windows"][i]
        ms = history(cal, w, 2 if s == "initial" else 1)
        ref = w["reference_month"]
        while source and month(u := next(iter(source)), 6) < ref:
            cache = {}
            mature(source, u, day, ref, cal, cache)
            batch = cache[u]
            learner.observe(
                u, [(bits, bad, benefit) for _, bits, bad, benefit in batch]
            )
            pending = issued.pop(u)
            if pending:
                train.append(
                    [(*pending[k], (bad, benefit)) for k, _, bad, benefit in batch]
                )
                last = u
        prices = {k: prod(cal[m][1][k] for m in ms) for k in cells}
        if t in source:
            issued[t] = {}
            for k, bits, f in source[t][1]:
                orig = learner.predict(bits)
                if orig is not None:
                    p = [v[2] for v in orig]
                    rank = percentile(k, direction(f), prices, donors)
                    issued[t][k] = (p, rank)
                    trace.append([t, k, p, rank])
        if t not in batches:
            continue
        weights = fit(train)
        for r in batches[t]:
            if learner.predict(r["bits"]) != r["p"]:
                raise ValueError("inconsistent donor fit")
            rank = percentile(r["city"], r["h"], prices, donors)
            p, flags = forecast(r["p"], rank, weights)
            r.update(
                base=r["p"],
                rank=rank,
                weights=weights,
                stack_months=len(train),
                stack_last=last,
                p=p,
                actions=flags,
            )
    return rows, trace


def changes(rows):
    data = [r for r in rows if r["p"] is not None]
    out = {"n": len(data), "months": len({r["origin"] for r in data})}
    for key, who in (("both", "PB"), ("new", "P"), ("old", "B")):
        keep = [r for r in data if r["actions"].rstrip("CD") == who]
        out[key] = [len(keep), sum(r["net"] for r in keep)]
    return out


def passes(q):
    v = q["all"]
    z = v["outside"]
    risk = v["risk"][0]
    return (
        accept(q, "P")
        and risk["month"][2] < min(risk["month"][:2])
        and z["new"][1] > z["old"][1]
        and z["new"][1] + z["both"][1] > 0
    )


def replay(panel, old, cal, parent, reference):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        z = out[s] = {"checks": {"independent": False}}
        for group in GROUPS:
            keys = g["groups"][group]
            pool = "market16" if group == "other48" else "other48"
            seq = tape if group == "primary" else tape[19:]
            rows, trace = stack(tape, g, s, g["groups"][pool], keys, cal)
            prior = parent[s][group]
            for r, a in zip(rows, prior["ledger"], strict=True):
                if r["base"] != a["p"] or any(
                    r[j] != a[j] for j in ("city", "origin", "bits", "R")
                ):
                    raise ValueError("changed original score")
            targets = labels(g["windows"], cal)
            settle(rows, targets, cal)
            q = z[group] = score(seq, keys, targets, rows, prior)
            q["donor_predictions"] = trace
            for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
                ref = reference[s][group][tag]["scores"]
                if any(q[tag]["scores"][a] != ref[a] for a in "JR"):
                    raise ValueError("unmatched baseline")
                q[tag]["previous"] = ref["P"]
                part = [r for r in rows if r["origin"] >= seq[i][0]]
                q[tag]["changes"] = changes(part)
                q[tag]["outside"] = changes(
                    [r for r in part if r["origin"][:7] != "2021-07"]
                )
    for group in GROUPS:
        rows = [r for z in out.values() for r in z[group]["ledger"]]
        for z in out.values():
            q = z[group]
            q["paired"] = dedup(rows, "P")
            z["checks"][group + "_P"] = passes(q)
            for a in "CD":
                z["checks"][group + "_" + a] = accept(q, a)
    return out
