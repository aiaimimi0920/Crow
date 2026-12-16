"""Rolling price-only students. Current teacher and outcomes never enter inference."""

from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from math import cos, pi, prod, sin
from statistics import median

import numpy as np

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .run_city_early_cross import cold

PARAMS = {
    "n_estimators": 64,
    "max_depth": 8,
    "min_samples_leaf": 24,
    "max_features": 0.75,
    "random_state": 20261215,
    "n_jobs": 1,
}


def returns(row, n):
    return (prod(row[-n:]) - 1000**n) / 10 ** (3 * n - 2)


def balance(xs):
    return sum(direction(x) for x in xs) / len(xs)


def features(paths, pool, month):
    if (
        not pool
        or len(set(pool)) != len(pool)
        or any(len(v) != 12 for v in paths.values())
    ):
        raise ValueError("incomplete feature window")
    if set(paths).intersection(HOLDOUT_CITIES):
        raise ValueError("reserved city")
    x: dict[str, list[float]] = {k: [] for k in paths}
    for n in (1, 3, 6, 12):
        growth = {k: returns(v, n) for k, v in paths.items()}
        group = [growth[k] for k in pool]
        mid, breadth = median(group), balance(group)
        for k, g in growth.items():
            rank = sum((v < g) + 0.5 * (v == g) for v in group) / len(group)
            x[k].extend((g, mid, breadth, g - mid, rank))
    before = {k: returns(v[:-3], 3) for k, v in paths.items()}
    prev = median([before[k] for k in pool])
    wave = [balance([paths[k][j] - 1000 for k in pool]) for j in (-3, -2, -1)]
    phase = month * pi / 6
    for k, vs in x.items():
        vs.extend([vs[5] - before[k], vs[6] - prev, *wave, sin(phase), cos(phase)])
    return x


def inputs(cal, w, lag, cities, pool):
    months = history(cal, w, lag)
    local = {k: cold([cal[d][1][k] for d in months]) for k in cities}
    m = months[-1]
    days = [add_months(m, j) for j in range(-11, 1)]
    if days[0] < min(cal):
        return local, None
    if any(str(cal[d][0]) > w["issued_on"] for d in days):
        raise ValueError("unpublished history")
    if any(not set(pool) <= cal[d][1].keys() for d in days):
        if days[0] >= date(2013, 1, 1):
            raise ValueError("missing donor history")
        return local, None
    paths = {k: [cal[d][1][k] for d in days] for k in set(cities).union(pool)}
    return local, features(paths, pool, date.fromisoformat(w["origin"]).month)


@dataclass(frozen=True)
class Month:
    origin: str
    end: str
    ready: str
    x: list
    teacher: list
    direct: list


def training_month(w, x, pool, cal):
    t = date.fromisoformat(w["origin"]).replace(day=1)
    days = [add_months(t, j) for j in range(1, 7)]
    ready = [str(cal[d][0]) for d in days]
    if min(ready) <= w["issued_on"] or max(ready) != w["label_ready"]:
        raise ValueError("wrong maturity")
    teacher, direct = [], []
    for k in pool:
        row = w["cities"][k]
        y = returns([cal[d][1][k] for d in days], 6)
        if abs(y - row["observed_pct"]) > 1e-10 or direction(y) != row["observed_sign"]:
            raise ValueError("different training label")
        teacher.append(direction(row["forecast_pct"]["L"]))
        direct.append([direction(y), y / 3])
    return Month(
        w["origin"],
        str(days[-1])[:7],
        max(ready),
        [x[k] for k in pool],
        teacher,
        direct,
    )


def admitted(months, reference, issued):
    result: list[Month] = []
    for row in months:
        if row.end < reference and row.ready < issued:
            if len(result) and row.origin != str(
                add_months(date.fromisoformat(result[-1].origin), 1)
            ):
                raise ValueError("gap in admitted months")
            result.append(row)
    return result


def fingerprint(a):
    return sha256(np.asarray(a, dtype="<f8").tobytes()).hexdigest()


def fit(months, current, cities):
    if len(months) < 36:
        return {}, {"months": len(months)}
    from sklearn.ensemble import ExtraTreesRegressor

    X = np.concatenate([r.x for r in months])
    T = np.concatenate([r.teacher for r in months])
    D = np.concatenate([r.direct for r in months])
    now = np.array([current[k] for k in cities])
    teacher = ExtraTreesRegressor(**PARAMS).fit(X, T).predict(now)
    direct = ExtraTreesRegressor(**PARAMS).fit(X, D).predict(now)
    output = {
        k: [float(a), float(b), float(y * 3)]
        for k, a, (b, y) in zip(cities, teacher, direct, strict=True)
    }
    return output, {
        "months": len(months),
        "first_origin": months[0].origin,
        "last_origin": months[-1].origin,
        "last_end": months[-1].end,
        "last_ready": max(r.ready for r in months),
        "sha256": [fingerprint(a) for a in (X, T, D, now)],
    }


def forecast(local, scores):
    calls = dict.fromkeys("CTDH", local)
    if scores is None or not direction(local):
        return calls
    a, b, value = scores
    if not direction(value):
        return calls
    for key, v in (("T", a), ("D", b), ("H", (a + b) / 2)):
        if direction(v):
            calls[key] = direction(v) * abs(value)
    return calls


def overlay(leader, scores):
    if scores is not None and direction(leader):
        a, b, _ = scores
        if max(direction(leader) * a, direction(leader) * b) <= -0.5:
            return -leader / 2
    return leader
