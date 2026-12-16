"""Learn the signed value of local strength on disjoint, settled donor cities."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from itertools import combinations
from math import prod
from statistics import mean

import numpy as np

from .city_resale_bankfork import settle
from .city_resale_citybank_source import CITIES
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def order(a, b):
    return (a > b) - (a < b)


def contrast(pairs):
    if len(pairs) < 2:
        raise ValueError("two donor cities required")
    total = [0, 0]
    for (a, x), (b, y) in combinations(pairs, 2):
        if a * b < 0:
            for j in (0, 1):
                total[j] += a * order(x[j], y[j])
    n = len(pairs)
    return [Fraction(v, n * (n - 1)) for v in total]


def learn(prior, donors, h, cal, m, at):
    _, pools = settle(prior, cal, m, at, donors)
    group, y, s = pools[h]
    d = Fraction(sum(y[k] == -h for k in group), len(group))
    e = contrast([(y[k], x) for k, x in group.items()])
    return [d, *e, Fraction(), s / 4]


def fit(selected, previous, donors, cal, m, at):
    estimates = {}
    for side, info in selected.items():
        h = int(side)
        if len(set(info["P"])) != 12:
            raise ValueError("incomplete or duplicated history")
        rows = [learn(previous[t], donors, h, cal, m, at) for t in info["P"]]
        estimates[h] = [mean(x) for x in zip(*rows, strict=True)]
    return estimates


def decide(calls, features, pairs, estimates):
    by = defaultdict(list)
    for i, j, info in pairs:
        if not info:
            continue
        h = calls[i]
        if h != calls[j] or not h:
            raise ValueError("not a same-side pair")
        d, *slopes = estimates[h]
        ranks = [order(x, y) for x, y in zip(features[i], features[j], strict=True)] + [
            0,
            1,
        ]
        for k, r in ((i, -h), (j, h)):
            by[k].append([d + r * v * u for v, u in zip(slopes, ranks, strict=True)])
    rows = {}
    for k, batch in by.items():
        probs = [mean(x) for x in zip(*batch, strict=True)]
        if min(probs) < 0 or max(probs) > 1:
            raise ValueError("risk outside bounds")
        scores = dict(zip("PBCD", probs, strict=True))
        rows[k] = {
            "actions": "".join(a for a, p in scores.items() if 2 * p > 1),
            "scores": {a: str(p) for a, p in scores.items()},
        }
    return rows


def replay(g, cal, lag, prior, fork):
    donors = sorted(set(g["groups"]["donors"]) - {"兰州"})
    if (
        len(donors) != 35
        or set(donors).intersection(CITIES)
        or set(donors).intersection(g["groups"]["primary"])
    ):
        raise ValueError("overlapping donors")
    previous = {}
    tape = []
    for w in g["windows"]:
        t = w["origin"]
        months = history(cal, w, lag)
        calls = {k: c["forecast_sign"]["A"] for k, c in w["cities"].items()}
        features = {
            k: [prod(cal[d][1][k] for d in months), c["forecast_pct"]["A"]]
            for k, c in w["cities"].items()
        }
        estimates = fit(
            prior["months"][t],
            previous,
            donors,
            cal,
            months[-1],
            date.fromisoformat(w["issued_on"]),
        )
        rows = decide(calls, features, fork[t][1], estimates)
        old = prior["rows"].get(t, {})
        if rows.keys() != old.keys() or any(
            ("D" in v["actions"]) != ("P" in old[k]["actions"]) for k, v in rows.items()
        ):
            raise ValueError("different stock control")
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": cells,
                "rows": rows,
                "rates": {str(k): list(map(str, v)) for k, v in estimates.items()},
            }
        )
        previous[t] = {"origin": t, "calls": calls, "features": features}
    return tape


def losses(seq, keys):
    stats = []
    for w in seq:
        v = np.zeros(6)
        for k, row in w["rows"].items():
            if k not in keys:
                continue
            c = w["cities"][k]
            target = int(c["forecast_sign"]["A"] * c["observed_sign"] < 0)
            v[:2] += [1, target]
            v[2:] += [
                (float(Fraction(row["scores"][arm])) - target) ** 2 for arm in "PBCD"
            ]
        stats.append(v)
    matrix = np.array(stats)
    n = len(matrix)
    starts = np.random.default_rng(20261216).integers(n, size=(4000, (n + 11) // 12))
    ids = ((starts[:, :, None] + np.arange(12)) % n).reshape(4000, -1)[:, :n]
    samples = matrix[ids].sum(axis=1)
    draws = samples[samples[:, 0] > 0]
    sums = matrix.sum(axis=0)
    ci = None
    if len(draws):
        gain = (draws[:, 3:] - draws[:, 2:3]) / draws[:, :1]
        ci = np.quantile(gain, [0.025, 0.975], axis=0).tolist()
    return {
        "n": int(sums[0]),
        "errors": int(sums[1]),
        "empty": 4000 - len(draws),
        "ci": ci,
        "brier": dict(zip("PBCD", (sums[2:] / sums[0]).tolist(), strict=True))
        if sums[0]
        else None,
    }
