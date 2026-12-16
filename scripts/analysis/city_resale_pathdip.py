"""Separate time selection from picking cities in the same turnover release."""

from collections import Counter
from itertools import groupby
from math import comb
from statistics import mean, median

from . import city_resale_origintrace as trace
from .city_resale_pathvolume import edition
from .city_resale_votetwin import CLOCK


def flags(mom, yoy, peers):
    if mom >= 0:
        return ""
    if yoy <= 0:
        return "B"
    center = median(peers)
    if mom > center:
        return "PBC"
    return "BCD" if mom < center else "BC"


def replay(g, tables, weekly, monthly):
    tape = []
    for w, ref in zip(g["windows"], tables, strict=True):
        t = w["origin"]
        kind, key, votes = edition(t, weekly, monthly)
        if t != ref["origin"] or (kind, key, votes) != (
            ref["kind"],
            ref["key"],
            ref["votes"],
        ):
            raise ValueError("different volume edition")
        if kind == "monthly":
            records = monthly[key]["cities"]
            values = {k: (records[k]["mom"], records[k]["yoy"]) for k in votes}
        elif kind == "weekly":
            values = {k: weekly[t[:7]]["rows"][k][-2:] for k in votes}
        else:
            values = {}
        cells = {}
        dip = {}
        for k, c in w["cities"].items():
            action = ""
            if k in ref["matched"] and c["forecast_sign"]["A"] == -1:
                m, y = values[k]
                action = flags(m, y, [v[0] for j, v in values.items() if j != k])
                dip[k] = [m, y, action]
            cells[k] = trace.apply(c, {"actions": action} if action else None)
        tape.append(
            {**{x: w[x] for x in CLOCK}, "kind": kind, "dip": dip, "cities": cells}
        )
    return tape


def distribution(n, rises, picks):
    return {
        i: comb(rises, i) * comb(n - rises, picks - i)
        for i in range(max(0, picks - n + rises), min(picks, rises) + 1)
    }


def allocation(blocks, arm):
    counts = {0: 1}
    marginal = []
    hits = size = successes = picked = 0
    expected = 0.0
    for rows in blocks:
        n = len(rows)
        rises = sum(y > 0 for _, y, _ in rows)
        take = sum(arm in a for _, _, a in rows)
        actual = sum(y > 0 and arm in a for _, y, a in rows)
        size += n
        successes += rises
        picked += take
        hits += actual
        expected += rises * take / n
        marginal.append(actual - rises * take / n)
        expanded = Counter()
        for i, ways in distribution(n, rises, take).items():
            for j, old in counts.items():
                expanded[i + j] += ways * old
        counts = expanded
    return {
        "picks": picked,
        "caught": hits,
        "pooled": picked * successes / size if size else None,
        "matched": expected,
        "city_gain": hits - expected,
        "drop_month": sum(marginal) - max(marginal) if marginal else None,
        "tail": sum(v for k, v in counts.items() if k >= hits) / sum(counts.values())
        if size
        else None,
    }


def month(rows):
    score = best = 0
    for _, tied in groupby(sorted(rows), key=lambda r: r[0]):
        score += sum(y for _, y, _ in tied)
        best = max(best, score)
    pairs = [
        int(a < b) + 0.5 * int(a == b)
        for a, x, _ in rows
        if x > 0
        for b, y, _ in rows
        if y <= 0
    ]
    return best, mean(pairs) if pairs else None


def summarize(tape, keys, kind):
    blocks = []
    ceiling = 0
    scores = []
    for w in tape:
        if w["kind"] != kind:
            continue
        rows = [
            (m, w["cities"][k]["observed_sign"], a)
            for k, (m, _, a) in w["dip"].items()
            if k in keys
        ]
        if rows:
            blocks.append(rows)
            cap, auc = month(rows)
            ceiling += cap
            if auc is not None:
                scores.append(auc)
    return {
        "n": sum(map(len, blocks)),
        "months": len(blocks),
        "rises": sum(y > 0 for rows in blocks for _, y, _ in rows),
        "oracle_prefix": ceiling,
        "comparable": len(scores),
        "auc": mean(scores) if scores else None,
        "arms": {a: allocation(blocks, a) for a in "PBCD"},
    }
