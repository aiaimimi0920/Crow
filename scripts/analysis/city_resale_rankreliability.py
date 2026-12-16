"""Estimate reversal risk in a separate cohort and assess proper scores by origin."""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from statistics import mean

import numpy as np

from .city_paired_study import month_counts
from .city_resale_flatfill import history
from .city_resale_yearmean import update
from .city_resale_zoneresidual import mature

ARMS = "PABCD"


def bands(values):
    ordered = sorted(values.values())
    return {
        k: 2 * (bisect_left(ordered, v) + bisect_right(ordered, v)) // len(ordered)
        for k, v in values.items()
    }


def classify(w):
    out = {}
    for h in (-1, 1):
        cs = w["cities"]
        group = {
            k: v
            for k, v in w["breadth"].items()
            if v["majority"] and cs[k]["forecast_sign"]["J"] == h
        }
        if len(group) < 8:
            continue
        size = bands({k: abs(cs[k]["forecast_pct"]["J"]) for k in group})
        local = bands({k: Fraction(-v["near"], v["months"]) for k, v in group.items()})
        for k in group:
            out[k] = (size[k], 0, local[k], h, (h, size[k]))
    return out


def wrong(c):
    return int(c["forecast_sign"]["J"] * c["observed_sign"] < 0)


class Rates:
    def __init__(self, donors, targets):
        if not donors or set(donors) & set(targets):
            raise ValueError("overlapping calibration groups")
        self.keys = sorted(donors)
        self.n: Counter = Counter()
        self.y: Counter = Counter()
        self.origins: list[str] = []

    def learn(self, w, labels):
        used = False
        for k in self.keys:
            if k in labels:
                used = True
                y = wrong(w["cities"][k])
                for arm, v in zip(ARMS, labels[k], strict=True):
                    self.n[arm, v] += 1
                    self.y[arm, v] += y
        if used:
            self.origins.append(w["origin"])

    def predict(self, label):
        if label is None or len(self.origins) < 24:
            return {}
        base = Fraction(self.y["A", 0] + 1, self.n["A", 0] + 2)
        return {
            a: float(
                base if a == "A" else (self.y[a, v] + 12 * base) / (self.n[a, v] + 12)
            )
            for a, v in zip(ARMS, label, strict=True)
        }


def replay(g, cal, lag):
    groups = g["groups"]
    fits = {
        k: Rates(groups[d], groups[k])
        for k, d in (("joint", "market16"), ("market16", "donors"))
    }
    tape = []
    cursor = 19
    labels = []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        labels.append(classify(w))
        while cursor < i and mature(
            g["windows"][cursor], cal, m, date.fromisoformat(w["issued_on"])
        ):
            for fit in fits.values():
                fit.learn(g["windows"][cursor], labels[cursor])
            cursor += 1
        cells = {}
        for k, c in w["cities"].items():
            pool = "joint" if k in groups["joint"] else "market16"
            label = labels[i].get(k)
            probs = fits[pool].predict(label)
            flags = "".join(a for a, p in probs.items() if p > 0.5)
            cells[k] = {
                **update(c, flags),
                "risk": probs,
                "quartile": label[0] if label else None,
            }
        train = {
            k: [len(f.origins), f.origins[-1] if f.origins else None]
            for k, f in fits.items()
        }
        tape.append({**w, "cities": cells, "training": train})
    return tape


def losses(c):
    y = wrong(c)
    return [(c["risk"][a] - y) ** 2 for a in ARMS]


def block_bounds(draws, sums, counts):
    n = draws @ counts
    if not np.all(n > 0):
        return None
    diff = draws @ (sums[:, [0]] - sums[:, 1:3])
    lo, hi = np.quantile(diff / n[:, None], [0.025, 0.975], axis=0)
    return {a: [float(l), float(h)] for a, l, h in zip("AB", lo, hi, strict=True)}


def scores(seq, members, mapping, blocks):
    rows = []
    sums = np.zeros((len(seq), len(ARMS)))
    counts = np.zeros(len(seq))
    regions: dict[str, float] = defaultdict(float)
    years: dict[str, float] = defaultdict(float)
    for i, w in enumerate(seq):
        for k in members:
            c = w["cities"][k]
            if c["risk"]:
                v = losses(c)
                rows.append(c)
                counts[i] += 1
                sums[i] += v
                regions[mapping[k]] += v[1] - v[0]
                years[w["origin"][:4]] += v[1] - v[0]
    use = counts > 0
    if not rows:
        return {"n": 0, "passed": False}
    daily = sums[use] / counts[use, None]
    metrics = {
        a: {
            "brier": float(sums[:, i].sum() / len(rows)),
            "monthly": float(daily[:, i].mean()),
        }
        for i, a in enumerate(ARMS)
    }
    bins = {}
    for q in range(4):
        part = [c for c in rows if c["quartile"] == q]
        bins[q] = {
            "n": len(part),
            "predicted": mean(c["risk"]["P"] for c in part) if part else None,
            "observed": mean(wrong(c) for c in part) if part else None,
        }
    passed = all(
        metrics["P"][x] < metrics[a][x] for a in "AB" for x in ("brier", "monthly")
    )
    bounds = {}
    if blocks:
        days = tuple(w["origin"] for w in seq)
        for b in (12, 24):
            ci = block_bounds(month_counts(days, b), sums, counts)
            bounds[b] = ci
            passed = passed and ci is not None and max(z[1] for z in ci.values()) < 0
    return {
        "n": len(rows),
        "months": int(use.sum()),
        "quartiles": bins,
        "metrics": metrics,
        "intervals": bounds,
        "passed": passed,
        "drop_province_saved": sum(regions.values()) - max([0, *regions.values()]),
        "drop_two_years_saved": sum(sorted([0, 0, *years.values()])[:-2]),
    }


def audit(seq, members, mapping):
    all_rows = scores(seq, members, mapping, True)
    recent = scores(seq[-70:], members, mapping, False)
    return {
        "all": all_rows,
        "recent": recent,
        "risk_passed": all_rows["passed"] and recent["passed"],
    }
