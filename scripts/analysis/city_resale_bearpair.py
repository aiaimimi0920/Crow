"""Learn within-month rescue priorities separately from the scarcity of rises."""

from collections import deque
from datetime import date
from itertools import pairwise

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathlocal import scaled, sigmoid, solve
from .city_resale_pathrank import mature
from .city_resale_pathrisk import ready
from .city_resale_votetwin import CLOCK


def features(a, changes):
    if len(changes) != 12:
        raise ValueError("need twelve observable changes")
    after = [y for x, y in pairwise(changes) if x < 0]
    values = [a, changes[-1], sum(changes[-3:]) / 3]
    for seq in (changes, after):
        values.extend(
            sum(op(x, 0) for x in seq) / max(1, len(seq)) for op in (max, min)
        )
    return np.array([*(scaled(v) for v in values), int(not after)])


def design(w, cal, m, at):
    months = [add_months(m, j) for j in range(-11, 1)]
    if any(cal[q][0] > at for q in months):
        raise ValueError("unpublished feature")
    out = {}
    for k, c in w["cities"].items():
        a = c["forecast_pct"]["A"]
        if direction(a) == -1:
            out[k] = (-1, features(a, [cal[q][1][k] - 1000 for q in months]))
    return out


def sample(data, labels, pool):
    keys = sorted(pool.intersection(data))
    if not keys:
        return None
    x = np.stack([data[k][1] for k in keys])
    y = np.array([labels[k] for k in keys])
    diff = (x[y == 1, None, :] - x[None, y == 0, :]).reshape(-1, x.shape[1])
    return x, y, diff


def weights(blocks):
    return np.concatenate([np.full(len(b), 1 / len(b)) for b in blocks])


def conditional(diffs, weight):
    # All rows are oriented winner minus nonwinner. No pair intercept.
    beta = np.zeros(diffs.shape[1])
    for _ in range(30):
        p = sigmoid(diffs @ beta)
        grad = beta + diffs.T @ (weight * (p - 1))
        if max(abs(grad)) < 1e-11:
            return beta
        hessian = np.eye(len(beta)) + (diffs.T * (weight * p * (1 - p))) @ diffs
        beta -= np.linalg.solve(hessian, grad)
    raise ArithmeticError("pair fit did not converge")


def intercept(offset, y, weight):
    # The half-event prior applies to the intercept only, not the offset.
    limit = float(np.max(np.abs(offset))) + 40
    lo, hi = -limit, limit
    for _ in range(60):
        b = (hi + lo) / 2
        if weight @ (sigmoid(b + offset) - y) + sigmoid(b) - 0.5 > 0:
            hi = b
        else:
            lo = b
    return (hi + lo) / 2


def fit(book):
    blocks = [v for v in book if v is not None]
    pairs = [d for _, _, d in blocks if len(d)]
    if len(book) != 36 or not pairs:
        return None
    x = np.vstack([v for v, _, _ in blocks])
    y = np.concatenate([v for _, v, _ in blocks])
    weight = weights([v for _, v, _ in blocks])
    diff, pair_weight = np.vstack(pairs), weights(pairs)
    coefs = {}
    for arm, n in (("P", x.shape[1]), ("B", 3)):
        slopes = conditional(diff[:, :n], pair_weight)
        bias = intercept(x[:, :n] @ slopes, y, weight)
        coefs[arm] = [bias, *slopes.tolist()]
    coefs["C"] = solve(np.column_stack((np.ones(len(x)), x)), y, weight).tolist()
    coefs["D"] = [intercept(np.zeros(len(y)), y, weight)]
    return {"beta": coefs, "months": len(blocks), "split": len(pairs)}


def predict(x, model):
    scores = {
        a: round(float(sigmoid(b[0] + x[: len(b) - 1] @ b[1:])), 12)
        for a, b in model["beta"].items()
    }
    return {"scores": scores, "actions": "".join(a for a in "PBCD" if scores[a] > 0.5)}


def replay(g, cal, stage):
    groups = g["groups"]
    pools = {"joint": set(groups["market16"]), "market16": set(groups["donors"])}
    excluded = set(groups["primary"] + groups["external"])
    for name, pool in pools.items():
        if pool.intersection(excluded.union(groups[name])):
            raise ValueError("training overlap")
    seq = g["windows"]
    books = {k: deque(maxlen=36) for k in pools}
    cursor = next(i for i, w in enumerate(seq) if w["origin"][:7] == "2014-02")
    start = cursor
    archive, tape = {}, []
    for i, w in enumerate(seq):
        at = date.fromisoformat(w["issued_on"])
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        rows, models = {}, {}
        if i >= start:
            data = archive[i] = design(w, cal, m, at)
            while cursor < i and ready(seq[cursor], m, at, cal):
                old = archive.pop(cursor)
                labels = mature(
                    seq[cursor], old, pools["joint"] | pools["market16"], cal, m, at
                )
                for name, pool in pools.items():
                    books[name].append(sample(old, labels, pool))
                cursor += 1
            for name in pools:
                if model := fit(books[name]):
                    models[name] = model
                    for k in groups[name]:
                        if k in data:
                            rows[k] = predict(data[k][1], model)
        cells = {}
        for k, c in w["cities"].items():
            info = rows.get(k)
            cells[k] = apply(c, info if info and info["actions"] else None)
        tape.append(
            {
                **{a: w[a] for a in CLOCK},
                "cities": cells,
                "rows": rows,
                "fits": models,
                "last": seq[cursor - 1]["origin"] if cursor > start else None,
            }
        )
    return tape
