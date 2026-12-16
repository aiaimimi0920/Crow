"""Online decomposition of consensus mistakes into monthly risk and local deviations."""

from __future__ import annotations

from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from datetime import date
from math import prod, tanh

import numpy as np

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_direction import direction
from .city_pmi_once import prices

ARMS = "NBDRAH"
SMALL = [0, 1, 2, 3, 4, 5, 6, 11, 12, 13, 14]
NEUTRAL = (1000, 1000**3, 1000**6, 1000) * 2


def features(books: tuple, m: date, day: str, city: str) -> tuple:
    values = []
    for cal in books:
        seq = prices(cal, m, city, 6, day)
        values.extend((seq[-1], prod(seq[-3:]), prod(seq), cal[m]["ticks"][city][1]))
    return tuple(values)


def ranks(x: tuple, peers: list, side: int) -> list:
    return [
        side * sum(direction(a - b) for b in other) / len(peers)
        for a, other in zip(x, zip(*peers, strict=True), strict=True)
    ]


def prepare(baseline, groups, local, other, m, day):
    if any(add_months(m, -5) < min(cal) for cal in (*local, *other)):
        return {}, {}
    basket = other[0][m]["ticks"].keys()
    if (
        not basket
        or basket & groups.keys()
        or (basket | groups.keys()) & set(HOLDOUT_CITIES)
    ):
        raise ValueError("invalid ranking basket")
    peers = [features(other, m, day, k) for k in sorted(basket)]
    index = ranks(NEUTRAL, peers, -1)
    totals = Counter()
    for k, n in baseline.items():
        totals[groups[k]] += direction(n)
    total = sum(totals.values())
    sides = {g: direction(total - v) for g, v in totals.items()}
    active = {}
    for k, n in baseline.items():
        s = direction(n)
        if s and s == sides[groups[k]]:
            x = [tanh(abs(n)), *ranks(features(local, m, day, k), peers, s)]
            active[k] = (s, x)
    return active, {s: [s * v for v in index] for s in (-1, 1)}


def cohorts(active, groups, allowed, excluded):
    bins = defaultdict(list)
    for k, (s, _) in active.items():
        if groups[k] in allowed and groups[k] != excluded:
            bins[s].append(k)
    return {s: keys for s, keys in bins.items() if len(keys) >= 2}


def design(active, keys, s, index):
    x = np.array([active[k][1] for k in keys])
    mean = x.mean(axis=0)
    z = np.array([1.0, s, *mean, *index[s]])
    return x, mean, z


@dataclass
class Fit:
    level: np.ndarray = field(default_factory=lambda: np.zeros((20, 20)))
    pairs: np.ndarray = field(default_factory=lambda: np.zeros((10, 10)))
    months: int = 0
    last_ready: str = ""
    last_origin: str = ""
    first_origin: str = ""

    def update(self, row, active, index, bins, ready):
        if not bins:
            return
        self.first_origin = self.first_origin or row["origin"]
        self.last_origin = row["origin"]
        self.last_ready = ready
        self.months += 1
        for s, keys in bins.items():
            x, _, z = design(active, keys, s, index)
            y = np.array(
                [(1 - s * row["cities"][k]["observed_sign"]) / 2 for k in keys]
            )
            v = np.append(z, y.mean())
            self.level += np.outer(v, v) / len(bins)
            # Sum_{i<j}(u_i-u_j)(u_i-u_j)' = n * centered scatter.
            u = np.column_stack((x, y))
            u -= u.mean(axis=0)
            self.pairs += 2 * (u.T @ u) / ((len(keys) - 1) * len(bins))

    def predict(self, active, keys, s, index, targets):
        if self.months < 24:
            return {}
        _, mean, z = design(active, keys, s, index)
        a = self.level[:-1, :-1] + np.diag([0] + [1] * 18)
        b = self.level[:-1, -1]
        level = float(z @ np.linalg.solve(a, b))
        reduced = float(z[SMALL] @ np.linalg.solve(a[np.ix_(SMALL, SMALL)], b[SMALL]))
        gram = self.pairs[:-1, :-1] + np.eye(9)
        rhs = self.pairs[:-1, -1]
        full = np.linalg.solve(gram, rhs)
        old = np.linalg.solve(gram[:5, :5], rhs[:5])
        out = {}
        for k in targets:
            dx = np.array(active[k][1]) - mean
            out[k] = {
                "B": float(level + dx @ full),
                "D": level,
                "R": float(reduced + dx[:5] @ old),
                "A": float(level + dx[0] * rhs[0] / gram[0, 0]),
            }
        return out


def project(row, scores):
    batch = {}
    for k, c in row["cities"].items():
        n = c["forecast_pct"]["N"]
        p = dict.fromkeys(ARMS, n)
        if k in scores:
            for a, v in scores[k].items():
                if v > 0.5:
                    p[a] = -n / 2
            if p["B"] != n:
                p["H"] = n / 2
        p["U"] = c["forecast_pct"]["U"]
        batch[k] = {
            **c,
            "forecast_pct": p,
            "forecast_sign": {a: direction(q) for a, q in p.items()},
        }
    return {"origin": row["origin"], "cities": batch}


def replay(windows, clock, groups, local, other, allowed):
    fits = {g: Fit() for g in sorted(set(groups.values()))}
    pending = deque()
    out, history = [], []
    last = None
    for w in windows:
        t = w["origin"]
        info = clock[t]
        at, ready = info["issued_on"], info["label_ready"]
        if (
            not t <= at < ready
            or (last and add_months(last, 1) != date.fromisoformat(t))
            or (pending and pending[-1][0] >= ready)
            or w["cities"].keys() != groups.keys()
        ):
            raise ValueError("misaligned rolling panel")
        last = date.fromisoformat(t)
        while pending and pending[0][0] < at:
            label, row, active, index, training = pending.popleft()
            for g, fit in fits.items():
                fit.update(row, active, index, training[g], label)
        m = date.fromisoformat(info["reference_month"] + "-01")
        base = {k: c["forecast_pct"]["N"] for k, c in w["cities"].items()}
        active, index = prepare(base, groups, local, other, m, at)
        scores, training, trace = {}, {}, {}
        for g, fit in fits.items():
            training[g] = cohorts(active, groups, allowed, g)
            for s, keys in training[g].items():
                targets = [k for k in active if groups[k] == g and active[k][0] == s]
                if targets:
                    scores.update(fit.predict(active, keys, s, index, targets))
            trace[g] = {
                "months": fit.months,
                "first": fit.first_origin,
                "last": fit.last_origin,
                "last_ready": fit.last_ready,
                "donors": training[g],
            }
        out.append(project(w, scores))
        history.append({"origin": t, "issued_on": at, "fits": trace, "scores": scores})
        pending.append((ready, w, active, index, training))
    return out, history
