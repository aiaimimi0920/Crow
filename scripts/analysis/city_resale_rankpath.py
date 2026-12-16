"""Cross-market learning of future ordinal returns with strict label maturity."""

from datetime import date
from fractions import Fraction
from math import prod
from statistics import median

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_yearspread import changes

ARMS = "PABCD"
SIGNALS = "PBCDJ"


def rank(values):
    if len(values) < 2:
        raise ValueError("need a cross section")
    x = np.asarray(values, dtype=object)
    return ((x[:, None] > x).sum(axis=1) - (x[:, None] < x).sum(axis=1)) / (len(x) - 1)


def design(cal, table, m, members, day):
    months = [add_months(m, -j) for j in range(6)]
    if max(table[m][0], *(cal[u][0] for u in months)) > day:
        raise ValueError("future feature")
    ticks = [[cal[u][1][k] for k in members] for u in months]
    columns = [
        *ticks,
        *[[prod(row) for row in zip(*ticks[:j], strict=True)] for j in (3, 6)],
        [table[m][1][k] for k in members],
    ]
    return np.column_stack([rank(v) for v in columns])


class Rolling:
    def __init__(self, cal, table, donors, lag):
        self.cal = cal
        self.table = table
        self.donors = sorted(donors)
        self.early = sorted(set(donors) & cal[min(cal)][1].keys())
        self.lag = lag
        self.next = add_months(min(cal), 5)
        self.gram = np.eye(9)
        self.rhs = np.zeros(9)
        self.n = 0

    def advance(self, m, day):
        while add_months(self.next, self.lag + 6) < m:
            u = self.next
            end = add_months(u, self.lag + 6)
            target = [add_months(end, -j) for j in range(6)]
            if max(self.cal[t][0] for t in target) >= day:
                raise ValueError("immature label")
            full = all(
                set(self.donors) <= self.cal[add_months(u, -j)][1].keys()
                for j in range(6)
            )
            keys = self.donors if full else self.early
            issue = (
                add_months(u, self.lag).replace(day=12)
                if self.lag == 2
                else self.cal[u][0]
            )
            x = design(self.cal, self.table, u, keys, issue)
            y = rank([prod(self.cal[t][1][k] for t in target) for k in keys])
            self.gram += x.T @ x / len(keys)
            self.rhs += x.T @ y / len(keys)
            self.n += 1
            self.next = add_months(u, 1)
        if self.n < 12:
            return None
        return np.linalg.solve(self.gram, self.rhs)

    def estimate(self, w, m, members):
        keys = sorted(members)
        if set(self.donors) & set(keys):
            raise ValueError("training panel overlaps targets")
        day = date.fromisoformat(w["issued_on"])
        beta = self.advance(m, day)
        if beta is None or any(
            not set(keys) <= self.cal[add_months(m, -j)][1].keys() for j in range(6)
        ):
            return {}, None
        x = design(self.cal, self.table, m, keys, day)
        scores = np.column_stack(
            (
                x @ beta,
                x[:, 0],
                x[:, 6],
                x[:, 8],
                [w["cities"][k]["forecast_pct"]["J"] for k in keys],
            )
        )
        rows = {
            k: {a: round(float(v) * 10**10) for a, v in zip(SIGNALS, row, strict=True)}
            for k, row in zip(keys, scores, strict=True)
        }
        bears = [
            row for k, row in rows.items() if w["cities"][k]["forecast_sign"]["J"] < 0
        ]
        med = {a: median([row[a] for row in bears]) for a in "PBCD"} if bears else {}
        return rows, {
            "months": self.n,
            "last_label": str(add_months(self.next, self.lag + 5))[:7],
            "beta": beta.tolist(),
            "median": med,
            "bears": len(bears),
        }


def decide(r, score, model):
    f = {a: r["forecast_pct"][a] for a in "NLJ"}
    active = changes(r, "A")
    if active and not score:
        raise ValueError("candidate before training readiness")
    med = model["median"] if model else {}
    for a in ARMS:
        change = active and (a == "A" or (a in med and score[a] < med[a]))
        f[a] = -f["J"] / 2 if change else f["J"]
    signs = {a: direction(v) for a, v in f.items()}
    if f["A"] != r["forecast_pct"]["A"] or len(set(map(bool, signs.values()))) != 1:
        raise ValueError("different coverage or pool")
    return {
        "forecast_pct": f,
        "forecast_sign": signs,
        "rank": score,
        "observed_pct": r["observed_pct"],
        "observed_sign": r["observed_sign"],
    }


def replay(g, cal, table, lag):
    groups = g["groups"]
    fits = {
        k: Rolling(cal, table, groups[train], lag)
        for k, train in (("joint", "market16"), ("market16", "donors"))
    }
    tape = []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        cells = {}
        models = {}
        for tag, fit in fits.items():
            members = (
                groups[tag] if i >= 19 else groups["primary"] if tag == "joint" else []
            )
            scores, model = fit.estimate(w, m, members) if i >= 19 else ({}, None)
            models[tag] = model
            for k in members:
                cells[k] = decide(w["cities"][k], scores.get(k), model)
        if cells.keys() != w["cities"].keys():
            raise ValueError("unbalanced evaluation panel")
        tape.append({**w, "models": models, "cities": cells})
    return tape


def audit(seq):
    expected = Fraction(0)
    best = pairs = mixed = 0
    wins = dict.fromkeys(SIGNALS, Fraction(0))
    for w in seq:
        rows = [c for c in w["cities"].values() if changes(c, "A")]
        if not rows:
            continue
        take = sum(changes(c, "P") for c in rows)
        gains = sorted([-c["observed_sign"] for c in rows], reverse=True)
        expected += Fraction(take * sum(gains), len(rows))
        best += sum(gains[:take])
        down = [c["rank"] for c in rows if c["observed_sign"] < 0]
        up = [c["rank"] for c in rows if c["observed_sign"] > 0]
        count = len(down) * len(up)
        if count:
            pairs += count
            mixed += 1
            for a in SIGNALS:
                wins[a] += Fraction(
                    sum(2 * (d[a] < u[a]) + (d[a] == u[a]) for d in down for u in up),
                    2 * count,
                )
    return {
        "pairs": pairs,
        "mixed": mixed,
        "order": {a: float(x / mixed) if mixed else None for a, x in wins.items()},
        "expected": float(expected),
        "best": best,
    }
