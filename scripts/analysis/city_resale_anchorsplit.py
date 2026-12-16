"""Separate city deviations from the common market in anchored direction scores."""

import numpy as np

from .city_direction import direction
from .city_resale_twinquarter import growth

WIDTH = 20
ARMS = "SDERVMJ"


def designs(x, mean):
    b = np.broadcast_to(mean, x.shape)
    dev = x - b
    return {
        "D": np.concatenate((x, b[..., :3]), axis=-1),
        "E": np.concatenate((x, b), axis=-1),
        "R": np.concatenate((dev[..., :3], x[..., 3:], b[..., :3]), axis=-1),
        "S": np.concatenate((dev, b), axis=-1),
    }


def ridge(features, target):
    size = features.shape[-1]
    a = features.reshape(-1, size)
    penalty = 6 * features.shape[1]
    return np.linalg.solve(a.T @ a + penalty * np.eye(size), a.T @ target.ravel())


def estimate(x, y, now):
    if x.shape[1] != WIDTH or y.shape != x.shape[:2]:
        raise ValueError("unexpected training universe")
    mean = x.mean(axis=1, keepdims=True)
    truth = y.mean(axis=1, keepdims=True)
    market = now[:WIDTH].mean(axis=0)
    test = now[WIDTH:]
    local_beta = ridge(x - mean, y - truth)
    market_beta = ridge(mean, truth)
    local = (test - market) @ local_beta
    common = np.full(len(test), market @ market_beta)
    train = designs(x, mean)
    check = designs(test, market)
    scores = {k: check[k] @ ridge(v, y) for k, v in train.items()}
    if not np.allclose(local + common, scores["S"], rtol=0, atol=1e-10):
        raise ValueError("non-orthogonal decomposition")
    scores.update(V=local, M=common, S=local + common)
    return {
        "n": len(y),
        "scores": {k: v.tolist() for k, v in scores.items()},
        "market_beta": market_beta.tolist(),
        "local_beta": local_beta.tolist(),
    }


def predict(ticks, public, windows, signs, lag, reference):
    past, labels = [], []
    archive = {}
    for i, w in enumerate(windows):
        t = w["origin"]
        m = i + 4 - lag
        day = w["issued_on"]
        if not public[m] <= day < public[m + 1]:
            raise ValueError("changed publication clock")
        while (end := len(labels) + 10) < m and public[end] < day:
            labels.append(
                [direction(growth(r)) for r in ticks[end - 5 : end + 1, :WIDTH].T]
            )
        now = np.column_stack(((ticks[m - 2 : m + 1].T - 1000) / 10, signs[i]))
        past.append(now[:WIDTH])
        if len(labels) < 36:
            continue
        result = estimate(np.array(past[: len(labels)]), np.array(labels), now)
        ref = reference[t]
        if result["n"] != ref["n"] or not np.allclose(
            result["scores"]["D"], ref["scores"]["D"], rtol=0, atol=1e-10
        ):
            raise ValueError("different direct estimate")
        archive[t] = result
    if archive.keys() != reference.keys():
        raise ValueError("different decision dates")
    return archive


def decide(n, record, j):
    f = dict.fromkeys("N" + ARMS, n)
    if not record or not direction(n):
        return f
    for k, scores in record["scores"].items():
        if direction(scores[j]) == -direction(n):
            f[k] = -n / 2
    if f["V"] != n and f["M"] != n:
        f["J"] = -n / 2
    return f
