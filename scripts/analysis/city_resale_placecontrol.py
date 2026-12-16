"""Matched donor sets: separate geographic content from shrinkage and diversification."""

from collections import Counter, defaultdict
from itertools import combinations, product
from math import copysign, fsum

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_centres import ROSTER
from .city_resale_depositcurve import available
from .city_resale_flatfill import history
from .city_resale_origintrace import apply, clean
from .city_resale_votetwin import CLOCK

ARMS = "ALZME"


def replacements(calls, local, peers, types):
    required = Counter(types[j] for j in peers)
    draws = []
    for tag, n in sorted(required.items()):
        pool = [
            calls[j]
            for j in sorted(calls.keys() - set(local))
            if types[j] == tag and direction(calls[j])
        ]
        if len(pool) < n:
            raise ValueError("insufficient matched donors")
        draws.append([fsum(x) for x in combinations(pool, n)])
    return np.fromiter((fsum(x) for x in product(*draws)), dtype=float)


def decision(a, local, away, tick):
    h = direction(a)
    near = direction(local) == -h
    far = direction(away) == -h
    confirms = h * (tick - 1000) < 0
    flags = (near and not far, near, far, near and far)
    return {
        "actions": "".join(
            b for b, ok in zip("PBCD", flags, strict=True) if ok and confirms
        ),
        "near": near,
        "far": far,
        "confirms": confirms,
    }


def province(group, calls, types, ticks, prior):
    sides = [
        [k for k in group if types[k][0] == flag and direction(calls[k])]
        for flag in (False, True)
    ]
    if not all(sides):
        return {}, {}
    denom = 4 * max(map(len, sides))
    neighbors = {k: sides[1 - i] for i, side in enumerate(sides) for k in side}
    local = {
        k: calls[k] + fsum(calls[j] - calls[k] for j in peers) / denom
        for k, peers in neighbors.items()
    }
    cancelled = not all(direction(v) for v in local.values())
    rows, forecasts = {}, {}
    for k, peers in neighbors.items():
        a = calls[k]
        value = a if cancelled else local[k]
        if abs(a + prior[k]["local"] - value) > 1e-12:
            raise ValueError("different local forecast")
        zero = a if cancelled else a * (1 - len(peers) / denom)
        outside = (
            np.array([a])
            if cancelled
            else zero + replacements(calls, group, peers, types) / denom
        )
        away = float(outside.mean())
        info = decision(a, value, away, ticks[k])
        rows[k] = {
            **info,
            "n": len(peers),
            "denom": denom,
            "draws": len(outside),
            "cancelled": cancelled,
            "local": value,
            "zero": zero,
            "away": away,
        }
        forecasts[k] = [value, zero, away, outside]
    return rows, forecasts


def replay(g, cal, lag, regions, prior):
    types = {
        k: (k in ROSTER, k in g["groups"]["market16"])
        for group in regions.values()
        for k in group
    }
    seq = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        t = w["origin"]
        calls = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
        rows, forecasts = {}, {}
        if t >= "2013-05":
            days = [add_months(m, i) for i in range(-5, 1)]
            if available(cal, days, w["issued_on"], types) == types.keys():
                for group in regions.values():
                    r, f = province(group, calls, types, cal[m][1], prior[t])
                    rows.update(r)
                    forecasts.update(f)
        if rows.keys() != {k for k, r in prior.get(t, {}).items() if "local" in r}:
            raise ValueError("different eligible cities")
        events = {k: r for k, r in rows.items() if r["near"] or r["far"]}
        cells = {k: apply(c, events.get(k)) for k, c in w["cities"].items()}
        seq.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": cells,
                "rows": events,
                "plans": rows,
                "forecasts": forecasts,
            }
        )
    return seq


def losses(a, y, forecasts):
    base = abs(a - y)
    if forecasts is None:
        return [base] * 5
    local, zero, away, draws = forecasts
    point = [
        abs(copysign(v, a) - y) if direction(v) else base for v in (local, zero, away)
    ]
    fold = np.where(np.abs(draws) > 1e-10, np.copysign(draws, a), a)
    return [base, *point, float(np.abs(fold - y).mean())]


def contrasts(rows):
    by = defaultdict(Counter)
    for r in rows:
        if r["near"]:
            key = f"{r['h']}:{int(r['confirms'])}:{int(r['far'])}"
            by[key][["lost", "flat", "saved"][r["net"] + 1]] += 1
    return {
        "cells": {k: dict(v) for k, v in by.items()},
        "ceiling": sum(max(v["saved"] - v["lost"], 0) for v in by.values()),
    }


def amplitude(seq, keys):
    records = []
    for w in seq:
        month = []
        for k in keys:
            c = w["cities"][k]
            errors = losses(
                c["forecast_pct"]["A"], c["observed_pct"], w["forecasts"].get(k)
            )
            wrong = c["forecast_sign"]["A"] != c["observed_sign"]
            month.append([errors, errors if wrong else [0] * 5])
        records.append(month)
    x = np.array(records)
    parts = {}
    for name, b in (
        ("all", x),
        ("recent", x[-70:]),
        ("outside", x[[clean(w["origin"]) for w in seq]]),
        ("late", x[[w["origin"] >= "2019-10" for w in seq]]),
    ):
        part = parts[name] = {}
        for i, k in enumerate(ARMS):
            part[k] = {
                "mae": float(b[:, :, 0, i].mean()),
                "wrong": float(b[:, :, 1, i].sum()),
            }
    n = len(seq)
    starts = np.random.default_rng(20261216).integers(n, size=(4000, (n + 11) // 12))
    samples = ((starts[:, :, None] + np.arange(12)) % n).reshape(4000, -1)[:, :n]
    monthly = x[:, :, 0, :].mean(axis=1)
    ci = {}
    for i, k in enumerate(ARMS):
        if k == "L":
            continue
        diff = monthly[:, i] - monthly[:, 1]
        ci[k] = np.quantile(diff[samples].mean(axis=1), [0.025, 0.975]).tolist()
    ok = all(
        ci[k][0] > 0
        and all(
            v["L"][metric] <= v[k][metric]
            for v in parts.values()
            for metric in ("mae", "wrong")
        )
        for k in ci
    )
    return {"parts": parts, "ci": ci, "geography_ok": ok}
