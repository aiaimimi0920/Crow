"""Separate current market exposure from within-direction rank differences."""

from collections import deque
from datetime import date
from fractions import Fraction
from math import prod

import numpy as np

from src.analysis.six_month.contracts import add_months

from . import city_resale_origintrace as trace
from . import city_resale_pathrisk as risk
from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_votetwin import CLOCK


def ranks(values):
    n = len(values)
    return [(sum((x > y) - (x < y) for y in values)) / (2 * n) for x in values]


def inputs(states, calls, ticks, groups):
    out = {}
    for group in ("joint", "market16"):
        for h in (-1, 1):
            ids = [k for k in groups[group] if states[k] and states[k][0] == h]
            rows = []
            for k in ids:
                a, b, c = ticks[k]
                rows.append(
                    (-abs(calls[k]), -h * a * b * c, -h * Fraction(c * c, a * b))
                )
            columns = [ranks(col) for col in zip(*rows, strict=True)]
            for k, x in zip(ids, zip(*columns, strict=True), strict=True):
                out[k] = (h, direction(prod(ticks[k]) - 10**9), np.array(x))
    return out


def mature(w, features, donors, cal, m, at):
    if not risk.ready(w, m, at, cal):
        raise ValueError("unavailable half-year")
    t = date.fromisoformat(w["origin"]).replace(day=1)
    months = [add_months(t, j) for j in range(1, 7)]
    if any(cal[q][0] >= at for q in months):
        raise ValueError("unpublished label")
    labels = {}
    for k in sorted(donors.intersection(features)):
        y = (prod(cal[q][1][k] for q in months) - 10**18) / 10**16
        if abs(w["cities"][k]["observed_pct"] - y) > 1e-10:
            raise ValueError("price path drift")
        labels[k] = int(features[k][0] * direction(y) < 0)
    return labels


def exposure(h, rows):
    n = len(rows)
    if not n:
        raise ValueError("empty donor month")
    return np.array(
        [1, sum(v[0] == h for v in rows) / n, sum(v[1] == h for v in rows) / n]
    )


def sufficient(features, labels, members):
    ids = sorted(members.intersection(features))
    rows = [features[k] for k in ids]
    stats = np.zeros((2, 3, 4))
    for h in (-1, 1):
        x = exposure(h, rows)
        subset = [k for k in ids if features[k][0] == h]
        if not subset:
            continue
        a = np.array([[*features[k][2], labels[k]] for k in subset], dtype=float)
        center = a.mean(axis=0)
        a -= center
        stats[0] += len(subset) * np.outer(x, [*x, center[-1]])
        stats[1] += a[:, :3].T @ a
    return stats / len(ids)


def fit(blocks):
    if len(blocks) != 36:
        raise ValueError("incomplete 36-month window")
    market, within = np.sum(blocks, axis=0)
    base = np.linalg.solve(market[:, :3] + np.diag([0, 1, 1]), market[:, 3])
    slopes = {}
    for key, idx in (("B", [0]), ("C", [1, 2]), ("P", [0, 1, 2])):
        w = np.zeros(3)
        w[idx] = np.linalg.solve(
            within[np.ix_(idx, idx)] + np.eye(len(idx)), within[idx, 3]
        )
        slopes[key] = w
    return market[0, 3] / 36, base, slopes


def predict(model, features, k, members):
    h, _, x = features[k]
    rows = [features[j] for j in sorted(members.intersection(features))]
    peers = [v[2] for v in rows if v[0] == h]
    u = x - np.mean(peers, axis=0) if peers else np.zeros(3)
    recent, base, slopes = model
    d = exposure(h, rows) @ base
    raw = {"recent": recent, "D": d, **{a: d + u @ w for a, w in slopes.items()}}
    # Canonicalize roundoff before testing ties in pair ordering and thresholds.
    scores = {a: round(max(0.0, min(1.0, float(v))), 12) for a, v in raw.items()}
    return {"scores": scores, "actions": "".join(a for a in "PBCD" if scores[a] > 0.5)}


def replay(panel, stage, cal, frozen):
    g = panel[stage]
    groups = g["groups"]
    pools = [set(groups[a]) for a in ("donors", "market16")]
    protected = set(groups["primary"] + groups["external"])
    if (
        pools[0] & pools[1]
        or (pools[0] | pools[1]) & protected
        or pools[0] | protected != set(groups["joint"])
    ):
        raise ValueError("invalid donor groups")
    # Share a fit only when the entire training universe is identical.
    cohort = {}
    for k in groups["joint"] + groups["market16"]:
        pool = pools[int(k in pools[1])]
        cohort[k] = frozenset(pool - {k})
    books = {members: deque(maxlen=36) for members in cohort.values()}
    seq = g["windows"]
    tape = []
    archive = {}
    cursor = 20
    for i, (w, parent) in enumerate(zip(seq, frozen, strict=True)):
        days = history(cal, w, 2 if stage == "initial" else 1)
        at = date.fromisoformat(w["issued_on"])
        features = {}
        if i >= 20:
            calls = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
            ticks = {k: tuple(cal[q][1][k] for q in days) for k in calls}
            features = inputs(risk.states(panel, stage, i), calls, ticks, groups)
            archive[i] = features
        while cursor < i and risk.ready(seq[cursor], days[-1], at, cal):
            past = archive.pop(cursor)
            labels = mature(seq[cursor], past, pools[0] | pools[1], cal, days[-1], at)
            for members, book in books.items():
                book.append(sufficient(past, labels, members))
            cursor += 1
        last = cursor - 1 if cursor > 20 else None
        if parent["origin"] != w["origin"] or parent["last"] != last:
            raise ValueError("maturity clock mismatch")
        models = {s: fit(list(b)) for s, b in books.items() if len(b) == 36}
        cells = {}
        for k, c in w["cities"].items():
            v = None
            members = cohort[k]
            if k in features and members in models:
                v = predict(models[members], features, k, members)
            old = parent["rows"].get(k)
            if old and (
                not v or abs(float(Fraction(old[4])) - v["scores"]["recent"]) > 1e-11
            ):
                raise ValueError("recent baseline mismatch")
            info = {"actions": v["actions"]} if v and v["actions"] else None
            cells[k] = dict(trace.apply(c, info), estimate=v)
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells, "last": last})
    return tape
