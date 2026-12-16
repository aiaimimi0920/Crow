"""Use only the already released prefix of five earlier forecasts as features."""

from collections import deque
from datetime import date
from math import prod

import numpy as np

from src.analysis.six_month.contracts import add_months

from . import city_resale_origintrace as trace
from . import city_resale_pathrank as rank
from . import city_resale_pathrisk as risk
from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_votetwin import CLOCK

WIDTH = {"B": 3, "C": 4, "D": 5, "P": 6}


def partial(seq, i, lag, cal, m, at, donors):
    observed = {}
    for j in range(1, 6):
        old = seq[i - lag - j]
        t = add_months(m, -j)
        if (
            i - lag - j < 19
            or old["origin"][:7] != str(t)[:7]
            or date.fromisoformat(old["issued_on"]) >= at
        ):
            raise ValueError("unavailable old call")
        months = [add_months(t, l) for l in range(1, j + 1)]
        if any(cal[q][0] > at for q in months):
            raise ValueError("unpublished prefix")
        observed[j] = {
            k: (
                direction(old["cities"][k]["forecast_pct"]["A"]),
                direction(prod(cal[q][1][k] for q in months) - 1000**j),
            )
            for k in donors
        }
    return observed


def market(features, obs, pool):
    rows = [features[k] for k in sorted(pool.intersection(features))]
    pairs = [
        (a, b) for batch in obs.values() for k, (a, b) in batch.items() if k in pool
    ]
    if len(pairs) != 5 * len(pool):
        raise ValueError("unbalanced prefix panel")
    total = len(pairs)
    z = sum(a * b < 0 for a, b in pairs) / total
    result = {}
    for h in (-1, 1):
        x = sum(b * h < 0 for _, b in pairs) / total
        y = sum(a * h < 0 for a, _ in pairs) / total
        result[h] = np.array([*rank.exposure(h, rows), x, y, z])
    return result


def sufficient(features, labels, pool, context):
    old = rank.sufficient(features, labels, pool)
    stats = np.zeros((6, 7))
    for h, x in context.items():
        ids = [k for k in pool if k in features and features[k][0] == h]
        if ids:
            rate = sum(labels[k] for k in ids) / len(ids)
            stats += x[1] * np.outer(x, [*x, rate])
    return old, stats


def fit(book):
    recent, _, slopes = rank.fit([v for v, _ in book])
    agg = np.sum([v for _, v in book], axis=0)
    models = {}
    for a, n in WIDTH.items():
        penalty = np.eye(n)
        penalty[0, 0] = 0
        models[a] = np.linalg.solve(agg[:n, :n] + penalty, agg[:n, -1])
    return recent, slopes["P"], models


def predict(model, context, features, pool, k):
    recent, slope, models = model
    h, _, ranked = features[k]
    peers = [
        features[j][2]
        for j in sorted(pool.intersection(features))
        if features[j][0] == h
    ]
    within = (ranked - np.mean(peers, axis=0)) @ slope if peers else 0
    scores = {"recent": round(float(recent), 12)}
    for a, beta in models.items():
        p = context[h][: len(beta)] @ beta + within
        scores[a] = round(min(1.0, max(0.0, float(p))), 12)
    return {"scores": scores, "actions": "".join(a for a in "PBCD" if scores[a] > 0.5)}


def replay(panel, stage, cal, frozen, plans):
    g = panel[stage]
    donors = set(g["groups"]["donors"] + g["groups"]["market16"])
    seq = g["windows"]
    lag = 2 if stage == "initial" else 1
    books = {k: deque(maxlen=36) for k in plans}
    tape = []
    archive = {}
    cursor = 26
    for i, (w, parent) in enumerate(zip(seq, frozen, strict=True)):
        days = history(cal, w, lag)
        at = date.fromisoformat(w["issued_on"])
        preds = {}
        contexts = {}
        if i >= 26:
            calls = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
            ticks = {k: tuple(cal[q][1][k] for q in days) for k in calls}
            f = rank.inputs(risk.states(panel, stage, i), calls, ticks, g["groups"])
            obs = partial(seq, i, lag, cal, days[-1], at, donors)
            contexts = {k: market(f, obs, pool) for k, (_, pool) in plans.items()}
            archive[i] = f, contexts
            while cursor < i and risk.ready(seq[cursor], days[-1], at, cal):
                prior, market_at_origin = archive.pop(cursor)
                labels = rank.mature(seq[cursor], prior, donors, cal, days[-1], at)
                for name, (_, members) in plans.items():
                    books[name].append(
                        sufficient(prior, labels, members, market_at_origin[name])
                    )
                cursor += 1
            for name, (ids, pool) in plans.items():
                if set(ids) & pool:
                    raise ValueError("contaminated fold")
                if len(books[name]) == 36:
                    model = fit(books[name])
                    for k in ids:
                        if k in f:
                            preds[k] = predict(model, contexts[name], f, pool, k)
        last = cursor - 1 if cursor > 26 else None
        if parent["origin"] != w["origin"] or (
            last is not None and parent["last"] != last
        ):
            raise ValueError("different clock")
        if last is not None and last >= 61 and parent["rows"].keys() != preds.keys():
            raise ValueError("different scoring rows")
        cells = {}
        for k, c in w["cities"].items():
            v = preds.get(k)
            if v and abs(v["scores"]["B"] - parent["rows"][k][4]) > 1e-11:
                raise ValueError("different control")
            info = {"actions": v["actions"]} if v and v["actions"] else None
            cells[k] = dict(trace.apply(c, info), estimate=v)
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": cells,
                "last": last,
                "prefix": {
                    name: values[1][3:].tolist() for name, values in contexts.items()
                },
            }
        )
    return tape
