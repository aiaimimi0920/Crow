"""Paired rolling ridge corrections fitted on mature labels from the opposite pool."""

from collections import Counter
from datetime import date

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import error, hit
from .city_paired_study import intervals
from .city_resale_flatfill import history
from .city_resale_zoneflow import area
from .run_city_buyer_funds import latest

WIDTH = {"P": 9, "A": 3, "B": 5, "C": 7, "D": 9}


def h(x, c):
    return x / (abs(x) + c)


def design(j, ticks, r, z):
    x, y, v = ticks
    local = [h(j, 2), h(v - 1000, 5), h(2 * v - x - y, 10)]
    sales = r["sales"]
    common = local + [h(sales["A"][i], 100) for i in (1, 3)]

    def gap(k):
        return sales[k][3] - r["investment"][k][2]

    def full(zone):
        return (
            common
            + [h(sales[zone][i] - sales["A"][i], 100) for i in (1, 3)]
            + [h(gap("A"), 100), h(gap(zone) - gap("A"), 100)]
        )

    keys = "ECWN" if "N" in sales else "ECW"
    p = full(z)
    return {
        "P": p,
        "A": local,
        "B": common,
        "C": p[:7],
        "D": full(keys[(keys.index(z) + 1) % len(keys)]),
    }


def features(w, cal, months, r):
    if not r or not r["investment"]:
        return {}
    out = {}
    for k, c in w["cities"].items():
        if not c["forecast_sign"]["J"]:
            continue
        z = area(k, r["sales"])
        if z != c["zone"]:
            raise ValueError("region changed")
        out[k] = (
            z,
            design(c["forecast_pct"]["J"], [cal[m][1][k] for m in months], r, z),
        )
    return out


def weights(zones):
    counts = Counter(zones)
    return np.array([1 / (len(counts) * counts[z]) for z in zones])


class Fit:
    def __init__(self, donors, targets):
        if set(donors) & set(targets) or not donors:
            raise ValueError("invalid donor pool")
        self.keys = sorted(donors)
        self.gram: dict[str, np.ndarray] = {a: np.eye(d) * 12 for a, d in WIDTH.items()}
        self.rhs: dict[str, np.ndarray] = {a: np.zeros(d) for a, d in WIDTH.items()}
        self.origins: list[str] = []

    def learn(self, w, features):
        cities = [k for k in self.keys if k in features]
        if not cities:
            return
        weight = weights([features[k][0] for k in cities])
        cells = [w["cities"][k] for k in cities]
        residual = np.clip(
            [c["observed_pct"] - c["forecast_pct"]["J"] for c in cells], -3, 3
        )
        for a in WIDTH:
            x = np.array([features[k][1][a] for k in cities])
            self.gram[a] += x.T @ (weight[:, None] * x)
            self.rhs[a] += x.T @ (weight * residual)
        self.origins.append(w["origin"])

    def snapshot(self):
        n = len(self.origins)
        return {
            "months": n,
            "first": self.origins[0] if n else None,
            "last": self.origins[-1] if n else None,
            "beta": {
                a: np.linalg.solve(self.gram[a], self.rhs[a]).tolist() for a in WIDTH
            }
            if n >= 12
            else {},
        }


def update(c, x, beta):
    f = {a: c["forecast_pct"][a] for a in "NLJ"}
    ready = bool(x and beta)
    for a in WIDTH:
        value = f["J"] + float(np.dot(x[1][a], beta[a])) if ready else f["J"]
        f[a] = value if direction(value) else f["J"]
    return {
        **{a: c[a] for a in ("observed_pct", "observed_sign", "zone", "rank")},
        "forecast_pct": f,
        "forecast_sign": {k: direction(v) for k, v in f.items()},
        "scored": ready,
    }


def mature(w, cal, m, day):
    origin = date.fromisoformat(w["origin"]).replace(day=1)
    target = [add_months(origin, i) for i in range(1, 7)]
    if target[-1] >= m:
        return False
    if max(cal[t][0] for t in target) >= day:
        raise ValueError("unpublished label")
    return True


def replay(g, cal, lag, series):
    groups = g["groups"]
    models = {
        k: Fit(groups[src], groups[k])
        for k, src in (("joint", "market16"), ("market16", "donors"))
    }
    if set(groups["donors"]) & (set(groups["primary"]) | set(groups["external"])):
        raise ValueError("evaluation cities in training")
    seq = g["windows"]
    tape = []
    inputs = []
    cursor = 19
    for i, w in enumerate(seq):
        months = history(cal, w, lag)
        r = latest(series, w["origin"], w["issued_on"]) if i >= 19 else None
        if w["plans"]["report"] != (r["observation_month"] if r else None):
            raise ValueError("different release clock")
        x = features(w, cal, months, r)
        inputs.append(x)
        while cursor < i and mature(
            seq[cursor], cal, months[-1], date.fromisoformat(w["issued_on"])
        ):
            for fit in models.values():
                fit.learn(seq[cursor], inputs[cursor])
            cursor += 1
        fits = {tag: fit.snapshot() for tag, fit in models.items()}
        rows = {}
        for k, c in w["cities"].items():
            pool = "joint" if k in groups["joint"] else "market16"
            rows[k] = update(c, x.get(k), fits[pool]["beta"])
        tape.append(
            {
                **w,
                "plans": {"report": w["plans"]["report"], "fits": fits},
                "cities": rows,
            }
        )
    return tape


def audit(seq, keys):
    lines = [[w["cities"][k] for k in keys] for w in seq]

    def delta(c):
        return error(c, "P") - error(c, "C")

    joint = np.array(
        [
            [
                sum(int(hit(c, "P")) - int(hit(c, "C")) for c in line),
                sum(delta(c) for c in line),
            ]
            for line in lines
        ]
    )
    ci = intervals(
        tuple(w["origin"] for w in seq), {"P-C": joint}, len(seq) * len(keys)
    )
    out = {"intervals": ci}
    for period, rows in (("all", lines), ("recent", lines[-70:])):
        n = len(rows) * len(keys)
        changes = [0.0, 0.0]
        for line in rows:
            for c in line:
                i = int(c["forecast_sign"]["P"] != c["forecast_sign"]["J"])
                changes[i] += error(c, "P") - error(c, "J")
        out[period] = {
            "months": sum(any(c["scored"] for c in line) for line in rows),
            "scored": sum(c["scored"] for line in rows for c in line),
            "same_mae_delta_pp": changes[0] / n,
            "flip_mae_delta_pp": changes[1] / n,
        }
    return out


def extra(z, d):
    scores = z["all"]["scores"]
    p = scores["P"]
    return all(
        p["hits"] >= scores[a]["hits"] and p["mae_pp"] < scores[a]["mae_pp"]
        for a in "ABCD"
    ) and all(v["P-C"]["mae_delta_pp"][1] < 0 for v in d["intervals"].values())
