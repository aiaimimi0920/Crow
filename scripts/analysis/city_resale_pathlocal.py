"""Reversal probabilities from the issued call and the city's own price tables."""

from collections import deque
from datetime import date

import numpy as np

from . import city_resale_origintrace as trace
from . import city_resale_pathrank as rank
from . import city_resale_pathrisk as risk
from .city_resale_flatfill import history
from .city_resale_votetwin import CLOCK


def scaled(x):
    return x / (2 + abs(x))


def design(call, state, ticks, bands):
    h, _, past, middle, _ = state
    base = [1, scaled(abs(call)), int(past), int(middle)]
    base.extend(scaled(h * (v - 1000)) for v in ticks)
    x = {"B": base, "C": base.copy(), "P": base.copy(), "D": base.copy()}
    for total, row in zip(ticks, bands, strict=True):
        missing = None in row
        rel = [0] * 3 if missing else [scaled(h * (v - total)) for v in row]
        for a, values in (("C", sorted(rel)), ("P", rel), ("D", rel[::-1])):
            x[a].extend([int(missing), *values])
    return x


def sigmoid(x):
    return 0.5 + 0.5 * np.tanh(x / 2)


def solve(x, y, weight):
    """Newton updates with a half-event intercept prior and unit slope penalty."""
    beta = np.zeros(x.shape[1])
    penalty = np.eye(len(beta))
    penalty[0, 0] = 0
    for _ in range(30):
        p = sigmoid(x @ beta)
        q = sigmoid(beta[0])
        grad = x.T @ ((p - y) * weight) + penalty @ beta
        grad[0] += q - 0.5
        if np.max(np.abs(grad)) < 1e-11:
            return beta
        hess = (x.T * (weight * p * (1 - p))) @ x + penalty
        hess[0, 0] += q * (1 - q)
        beta -= np.linalg.solve(hess, grad)
    raise ArithmeticError("local logit did not converge")


def batch(features, labels, members):
    keys = sorted(members.intersection(features))
    if not keys:
        raise ValueError("empty donor month")
    return (
        {a: np.array([features[k][a] for k in keys]) for a in "BCP"},
        np.array([labels[k] for k in keys]),
    )


def fit(book):
    if len(book) != 36:
        raise ValueError("incomplete history")
    labels = np.concatenate([y for _, y in book])
    weights = np.concatenate([np.full(len(y), 1 / len(y)) for _, y in book])
    slopes = {
        a: solve(np.vstack([x[a] for x, _ in book]), labels, weights) for a in "BCP"
    }
    return round(float(weights @ labels / 36), 12), slopes


def predict(model, features):
    recent, slopes = model
    scores = {"recent": recent}
    for a, x in features.items():
        beta = slopes["P" if a == "D" else a]
        scores[a] = round(float(sigmoid(x @ beta)), 12)
    return {"scores": scores, "actions": "".join(a for a in "PBCD" if scores[a] > 0.5)}


def replay(panel, stage, cal, bands, plans, control):
    g = panel[stage]
    seq = g["windows"]
    donors = set(g["groups"]["donors"] + g["groups"]["market16"])
    books = {k: deque(maxlen=36) for k in plans}
    archive = {}
    cursor = 26
    tape = []
    for i, (w, ref) in enumerate(zip(seq, control, strict=True)):
        days = history(cal, w, 2 if stage == "initial" else 1)
        at = date.fromisoformat(w["issued_on"])
        f = {}
        if i >= 26:
            if any(cal[m][0] > at for m in days):
                raise ValueError("unpublished local prices")
            states = risk.states(panel, stage, i)
            for k, state in states.items():
                if state:
                    f[k] = design(
                        w["cities"][k]["forecast_pct"]["A"],
                        state,
                        [cal[m][1][k] for m in days],
                        [bands[m][k] for m in days],
                    )
            archive[i] = f, {k: states[k] for k in f}
        while cursor < i and risk.ready(seq[cursor], days[-1], at, cal):
            old, sides = archive.pop(cursor)
            labels = rank.mature(seq[cursor], sides, donors, cal, days[-1], at)
            for name, (_, pool) in plans.items():
                books[name].append(batch(old, labels, pool))
            cursor += 1
        preds = {}
        fits = {}
        for name, (ids, pool) in plans.items():
            if set(ids) & pool:
                raise ValueError("contaminated donor pool")
            if len(books[name]) == 36:
                model = fit(books[name])
                fits[name] = {a: v.tolist() for a, v in model[1].items()}
                for k in ids:
                    if k in f:
                        preds[k] = predict(model, f[k])
        last = cursor - 1 if cursor > 26 else None
        if (
            ref["origin"] != w["origin"]
            or ref["last"] != last
            or ref["rows"].keys() != preds.keys()
            or any(
                abs(v["scores"]["recent"] - ref["rows"][k][1]) > 1e-11
                for k, v in preds.items()
            )
        ):
            raise ValueError("different coverage, labels or clock")
        cells = {}
        for k, c in w["cities"].items():
            v = preds.get(k)
            info = {"actions": v["actions"]} if v and v["actions"] else None
            cells[k] = dict(trace.apply(c, info), estimate=v)
        tape.append(
            {**{x: w[x] for x in CLOCK}, "cities": cells, "last": last, "fits": fits}
        )
    return tape
