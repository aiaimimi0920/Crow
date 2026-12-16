"""Calibrate bearish reversal odds while keeping the pair model's order."""

from collections import deque
from datetime import date

import numpy as np

from .city_resale_bearpair import design
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathlocal import sigmoid
from .city_resale_pathrank import mature
from .city_resale_pathrisk import ready
from .city_resale_votetwin import CLOCK


def calibrate(offset, target, weights, feature):
    x = np.column_stack((np.ones(len(offset)), feature))
    b = np.zeros(2)
    for _ in range(40):
        prob = sigmoid(offset + x @ b)
        q = sigmoid(b[0])
        grad = x.T @ (weights * (prob - target)) + [q - 0.5, b[1]]
        if max(abs(grad)) < 1e-11:
            return b.tolist()
        hess = (x.T * (weights * prob * (1 - prob))) @ x + np.diag([q * (1 - q), 1])
        b -= np.linalg.solve(hess, grad)
    raise ArithmeticError("offset logit did not converge")


def fit(book, size, model):
    if len(book) != 36:
        raise ValueError("incomplete calibration history")
    rows = [(x, y) for x, y in book if len(y)]
    if len(rows) != model["months"]:
        raise ValueError("different donor history")
    base, *slopes = model["beta"]["P"]
    offset = np.vstack([x for x, _ in rows]) @ slopes
    y = np.concatenate([y for _, y in rows])
    counts = np.concatenate([np.full(len(v), len(v)) for _, v in rows])
    breadth = 2 * counts / size - 1
    out = {}
    for arm in "PBCD":
        weights = np.full(len(y), 1 / size) if arm in "PB" else 1 / counts
        feature = breadth if arm in "PC" else np.zeros(len(y))
        out[arm] = calibrate(offset, y, weights, feature)
    if abs(out["D"][0] - base) > 1e-9:
        raise ValueError("changed reference intercept")
    out["D"] = [base, 0.0]
    return out


def predict(data, keys, model, params, reference):
    members = sorted(set(keys).intersection(data))
    h = len(members) / len(keys)
    slopes = model["beta"]["P"][1:]
    out = {}
    last = {a: -1 for a in params}
    for v, k in sorted((float(data[k][1] @ slopes), k) for k in members):
        scores = {
            a: round(float(sigmoid(v + b + s * (2 * h - 1))), 12)
            for a, (b, s) in params.items()
        }
        if scores["D"] != reference[k]["scores"]["P"] or any(
            scores[a] < last[a] for a in params
        ):
            raise ValueError("changed reference probability or ranking")
        out[k] = {
            "scores": scores,
            "h": h,
            "actions": "".join(a for a in "PBCD" if scores[a] > 0.5),
        }
        last = scores
    return out


def replay(g, cal, stage, prior):
    groups = g["groups"]
    pools = {"joint": set(groups["market16"]), "market16": set(groups["donors"])}
    books = {k: deque(maxlen=36) for k in pools}
    pending = deque()
    last = None
    tape = []
    for w in g["windows"]:
        t = w["origin"]
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        at = date.fromisoformat(w["issued_on"])
        rows, models = {}, {}
        if t[:7] >= "2014-02":
            data = design(w, cal, m, at)
            while pending and ready(pending[0][0], m, at, cal):
                old, features = pending.popleft()
                last = old["origin"]
                y = mature(
                    old, features, pools["joint"] | pools["market16"], cal, m, at
                )
                for name, pool in pools.items():
                    ids = sorted(pool.intersection(features))
                    books[name].append(
                        ([features[k][1] for k in ids], [y[k] for k in ids])
                    )
            pending.append((w, data))
            ref = prior["models"].get(t)
            if (ref["last"] if ref else None) != last:
                raise ValueError("different maturity clock")
            if ref:
                for name, model in ref["fits"].items():
                    params = fit(books[name], len(pools[name]), model)
                    models[name] = params
                    rows.update(
                        predict(
                            data, groups[name], model, params, prior["rows"].get(t, {})
                        )
                    )
        if rows.keys() != prior["rows"].get(t, {}).keys():
            raise ValueError("different scored observations")
        cells = {}
        for k, c in w["cities"].items():
            info = rows.get(k)
            cells[k] = apply(c, info if info and info["actions"] else None)
        tape.append(
            {**{a: w[a] for a in CLOCK}, "cities": cells, "rows": rows, "fits": models}
        )
    return tape
