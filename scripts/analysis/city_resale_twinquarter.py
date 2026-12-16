"""Independent early and late legs of the original six-month city target."""

from collections import Counter
from math import prod

import numpy as np

from .city_direction import direction
from .city_direction_metrics import hit
from .city_fold_harness import project
from .city_paired_study import summarize

PAIRS = ("B-N", "C-N", "D-N", "P-N", "S-N", "B-C", "B-D", "B-P", "B-S")


def growth(ticks):
    return 100 * (prod(int(x) for x in ticks) / 1000 ** len(ticks) - 1)


def labels(ticks):
    if len(ticks) != 6:
        raise ValueError("need six months")
    return [direction(growth(seq)) for seq in (ticks[:3], ticks[3:], ticks)]


def design(ticks, width):
    local = (np.array(ticks, dtype=float).T - 1000) / 10
    mean = local[:width].mean(axis=0)
    return np.column_stack(
        (np.ones(len(local)), local, np.broadcast_to(mean, local.shape))
    )


class Ridge:
    def __init__(self, targets):
        self.gram = np.diag([0.0] + [6.0] * 6)
        self.rhs = np.zeros((7, targets))
        self.n = 0

    def add(self, x, y):
        self.gram += x.T @ x / len(x)
        self.rhs += x.T @ y / len(x)
        self.n += 1

    def fit(self):
        return np.linalg.solve(self.gram, self.rhs)


def train(ticks, public, windows, width, lag):
    """Columns 0..width-1 are the training cities; all others are evaluation only."""
    first, full = Ridge(1), Ridge(3)
    xs = []
    forecasts = {}
    for i, w in enumerate(windows):
        t = i + 4
        m = t - lag
        day = w["issued_on"]
        if not public[m] <= day < public[m + 1]:
            raise ValueError("wrong release date")
        x = design(ticks[m - 2 : m + 1], width)
        for horizon, fit in ((3, first), (6, full)):
            while (end := fit.n + 4 + horizon) < m and public[end] <= day:
                y = ticks[fit.n + 5 : end + 1, :width].T
                if horizon == 3:
                    targets = [[direction(growth(v))] for v in y]
                else:
                    targets = [labels(v) for v in y]
                fit.add(xs[fit.n], np.array(targets))
        xs.append(x[:width])
        if full.n >= 36:
            pred = x[width:] @ np.column_stack((first.fit(), full.fit()))
            forecasts[w["origin"]] = {
                "early_n": first.n,
                "full_n": full.n,
                "values": pred.tolist(),
            }
    return forecasts


def decide(n, pred):
    arms = dict.fromkeys("NBCDPS", n)
    if pred is None:
        return arms
    a, c, b, d = [direction(v) * direction(n) < 0 for v in pred]
    for k, change in (("B", a and b), ("C", c and b), ("D", d), ("P", a), ("S", b)):
        if change:
            arms[k] = -n / 2
    return arms


def replay(windows, forecasts, cities, actual):
    out = []
    counts = {k: Counter() for k in ("both", "early_only", "late_only")}
    spaced = Counter()
    previous = {}
    index = {k: i for i, k in enumerate(cities)}
    for i, w in enumerate(windows):
        t = w["origin"]
        cells = {}
        for k, c in w["cities"].items():
            pred = forecasts[t]["values"][index[k]] if t in forecasts else None
            n = c["forecast_pct"]["N"]
            f = decide(n, pred)
            cells[k] = project(c, f)
            if t not in actual:
                if pred is not None:
                    raise ValueError("missing target")
                continue
            ticks = actual[t][:, index[k]]
            if abs(growth(ticks) - c["observed_pct"]) > 1e-9:
                raise ValueError("unmatched six-month target")
            a, b = f["P"] != n, f["S"] != n
            if a or b:
                arm = "both" if a and b else "early_only" if a else "late_only"
                y = labels(ticks)
                flipped = -direction(n)
                counts[arm].update(
                    n=1,
                    first=int(y[0] == flipped),
                    second=int(y[1] == flipped),
                    half=int(y[2] == flipped),
                    original=int(y[2] == -flipped),
                )
            if f["B"] != n and i - previous.get(k, -6) >= 6:
                previous[k] = i
                spaced.update(
                    n=1, net=int(hit(cells[k], "B")) - int(hit(cells[k], "N"))
                )
        out.append({"origin": t, "cities": cells})
    return out, counts, spaced


def evaluate(rows, counts, spaced):
    result = {"legs": counts, "spaced": spaced}
    checks = {}
    for key, seq in (("all", rows), ("recent", rows[-70:])):
        result[key] = g = summarize(seq, PAIRS)
        diff = g["pairs"]["B-N"]
        checks[key] = (
            diff["net"] > 0
            and diff["mae_delta_pp"] <= 0
            and g["scores"]["N"]["coverage"] == g["scores"]["B"]["coverage"]
        )
    full = result["all"]
    checks["controls"] = all(full["pairs"]["B-" + k]["net"] > 0 for k in "CDPS")
    checks["intervals"] = all(
        g["B-N"]["hit_delta_pp"][0] > 0 for g in full["intervals"].values()
    )
    checks["spaced"] = spaced["net"] > 0
    return {**result, "checks": checks}
