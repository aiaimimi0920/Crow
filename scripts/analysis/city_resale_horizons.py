"""Direct monthly log changes with a separate as-of prefix for each horizon."""

from datetime import date
from math import log

import numpy as np

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from . import city_resale_identity as identity
from .city_direction import direction
from .city_fold_harness import project
from .city_reversal_metrics import paired

ARMS = "NBDFCSLQT"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def month(w, j):
    t = date.fromisoformat(w["origin"]).replace(day=1)
    return add_months(t, j + 1)


def labels(cal, keys, m):
    return [100 * log(cal[m]["ticks"][k][0] / 1000) for k in keys]


def extend(history, cal, keys, schedule, i):
    info = schedule[i]
    for j, series in enumerate(history):
        while len(series) < i:
            m = month(schedule[len(series)], j)
            if str(m)[:7] >= info["reference_month"]:
                break
            if cal[m]["public_by_day"] >= info["issued_on"]:
                raise ValueError("unpublished monthly training label")
            series.append(labels(cal, keys, m))


def weights(x, h):
    # Work in feature space. The same row weights apply to every mature response.
    past = x[:, :h]
    gram = past.transpose(0, 2, 1) @ past
    a = np.linalg.solve(gram + 12 * np.eye(gram.shape[-1]), x[:, -1, :, None])
    return (past @ a)[:, :, 0]


def predict(x, series, signs):
    full = len(signs)
    w = weights(x, full)
    common = np.array([v[:full] for v in series])
    parts = (w.T * common).sum(axis=1).T
    direct = (w.T * common.sum(axis=0)).sum(axis=0)
    if not np.allclose(parts.sum(axis=1), direct, rtol=0, atol=1e-10):
        raise ValueError("nonlinear sum of matched predictions")
    updated = parts.copy()
    for j, v in enumerate(series):
        if len(v) > full:
            updated[:, j] = (weights(x, len(v)).T * np.array(v)).sum(axis=0)
    return updated, parts, direct, (w.T * np.array(signs)).sum(axis=0)


def decide(n, b, f, c, t, d):
    s = direction(n)

    def against(v):
        return direction(v) * s < 0

    def both(v):
        return against(sum(v[:3])) and against(sum(v[3:]))

    actions = {
        "B": both(b),
        "D": against(d),
        "F": both(f),
        "C": both(c),
        "T": against(t),
        "S": against(sum(b)),
        "L": against(sum(b[:3])),
        "Q": against(sum(b[3:])),
    }
    return {"N": n, **{a: -n / 2 if ok else n for a, ok in actions.items()}}


def replay(windows, clock, book, ids, train):
    own, peers = book
    keys = sorted(ids)
    others = sorted(peers[min(peers)]["ticks"])
    if set(keys) & set(others) or (set(keys) | set(others)) & set(HOLDOUT_CITIES):
        raise ValueError("overlapping or reserved cities")
    schedule = [clock[w["origin"]] for w in windows]
    history = [[] for _ in range(6)]
    full, plain, rows, signs = [], [], [], []
    for i, (w, h) in enumerate(zip(windows, identity.histories(schedule), strict=True)):
        info = schedule[i]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        n = [w["cities"][k]["forecast_pct"]["N"] for k in keys]
        x, z = identity.design(
            identity.tape(own, keys, m, at), identity.tape(peers, others, m, at), n
        )
        full.append(np.column_stack((x, np.tile(z.ravel(), (len(keys), 1)))))
        plain.append(x)
        extend(history, own, keys, schedule, i)
        if len(history[-1]) != h:
            raise ValueError("unmatched six-month maturity")
        while len(signs) < h:
            old = windows[len(signs)]["cities"]
            signs.append([old[k]["observed_sign"] for k in keys])
        if h >= identity.MIN_HISTORY:
            b, c, t, d = predict(np.array(full).transpose(1, 0, 2), history, signs)
            f = predict(np.array(plain).transpose(1, 0, 2), history, signs)[0]
        cells = {}
        for j, k in enumerate(keys):
            p, detail = dict.fromkeys(ARMS, n[j]), None
            if h >= identity.MIN_HISTORY:
                p = decide(n[j], b[j], f[j], c[j], t[j], d[j])
                detail = {
                    "counts": list(map(len, history)),
                    "B": b[j],
                    "F": f[j],
                    "C": c[j],
                }
            cells[k] = {**project(w["cities"][k], p), "monthly": detail}
        rows.append({"origin": w["origin"], "cities": cells})
    # Do not materialise any future component until all decisions have been made.
    for w in rows:
        truth = np.array([labels(own, keys, month(w, j)) for j in range(6)])
        for k, y in zip(keys, truth.T, strict=True):
            c = w["cities"][k]
            if abs(100 * np.expm1(sum(y) / 100) - c["observed_pct"]) > 1e-9:
                raise ValueError("different realised return")
            if c["monthly"] is not None:
                c["monthly"]["truth"] = y
    return rows


def audit(rows):
    cs = [c for w in rows for c in w["cities"].values() if c.get("monthly")]
    counts = {
        w["origin"]: next(iter(w["cities"].values()))["monthly"]["counts"]
        for w in rows
        if next(iter(w["cities"].values())).get("monthly")
    }
    y = np.stack([c["monthly"]["truth"] for c in cs])
    stats = {}
    for a in "BFC":
        z = np.stack([c["monthly"][a] for c in cs])
        stats[a] = {
            "mse": np.mean((z - y) ** 2, axis=0).tolist(),
            "hits": (np.sign(z) == np.sign(y)).sum(axis=0).tolist(),
        }
    splits = {}
    for a in "CF":
        for arm, other in (("B", a), (a, "B")):
            part = [
                c
                for c in cs
                if c["forecast_sign"][arm]
                != c["forecast_sign"]["N"]
                == c["forecast_sign"][other]
            ]
            splits[arm + "_not_" + other] = paired(part, arm, "N")
    return {"mature": counts, "n": len(cs), "stats": stats, "splits": splits}


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "FCST":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    m = g["audit"]["stats"]
    for i in [0, 3]:
        checks["mse_" + str(i + 1)] = sum(m["B"]["mse"][i : i + 3]) < sum(
            m["F"]["mse"][i : i + 3]
        )
    return {}
