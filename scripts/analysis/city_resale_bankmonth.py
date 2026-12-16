"""Disjoint prequential split calibration and post-settlement Brier decomposition."""

from collections import Counter, defaultdict, deque
from datetime import date
from fractions import Fraction
from itertools import product
from math import prod
from statistics import fmean

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_localbond import interval
from .city_resale_origintrace import apply
from .city_resale_pathrisk import ready
from .city_resale_votetwin import CLOCK


def features(a, b, base, analogue, spread):
    h = direction(a)
    if not h or direction(b) != h or not 0 < spread <= 42:
        raise ValueError("invalid pair")
    u, v = (1 / (1 + abs(x)) for x in (a, b))
    return [1, h, base, analogue - base, u + v, abs(u - v), -h * (u - v), spread / 42]


def settle(w, cal, m, at):
    t = date.fromisoformat(w["origin"]).replace(day=1)
    target = [add_months(t, j) for j in range(1, 7)]
    if target[-1] >= m or any(cal[d][0] >= at for d in target):
        raise ValueError("premature calibration")
    values = {}
    for i, j, x in w["examples"]:
        if "北京" in (i, j):
            continue
        a, b = [prod(cal[d][1][k] for d in target) - 10**18 for k in (i, j)]
        values[i, j] = (x, int(a * b < 0) - x[2])
    return values


def train(book, i, j, x):
    if len(book) != 36:
        return None
    gram = np.eye(8)
    rhs = np.zeros(8)
    n = months = 0
    for series in book:
        rows = [
            v for (k, l), v in series.items() if i not in (k, l) and j not in (k, l)
        ]
        if not rows:
            continue
        design, errors = zip(*rows, strict=True)
        a = np.array(design)
        gram += a.T @ a / len(a)
        rhs += a.T @ errors / len(a)
        n += len(a)
        months += 1
    if months < 12:
        return None
    scores = {}
    for arm, k in zip("PBC", (8, 6, 2), strict=True):
        coef = np.linalg.solve(gram[:k, :k], rhs[:k])
        value = x[2] + float(coef @ x[:k])
        scores[arm] = min(1.0, max(0.0, value))
    scores["D"] = x[2]
    return {"n": n, "months": months, "scores": scores}


def replay(g, cal, lag, quotes, prior):
    book = deque(maxlen=36)
    tape = []
    cursor = 0
    for w in g["windows"]:
        t = w["origin"]
        m = history(cal, w, lag)[-1]
        at = date.fromisoformat(w["issued_on"])
        while cursor < len(tape) and ready(tape[cursor], m, at, cal):
            book.append(settle(tape[cursor], cal, m, at))
            cursor += 1
        q = quotes[t]
        if q and q["last"] >= w["issued_on"]:
            raise ValueError("unclosed quote")
        batch = []
        fits = []
        votes = defaultdict(list)
        for i, j, info in prior[t][1]:
            if not info:
                continue
            a, b = (w["cities"][k]["forecast_pct"]["A"] for k in (i, j))
            base, analogue = (float(Fraction(info[k])) for k in ("b", "q"))
            high, low = (sum(q["votes"][k][1]) for k in (i, j))
            x = features(a, b, base, analogue, high - low)
            batch.append((i, j, x))
            z = train(book, i, j, x)
            fits.append([i, j, z])
            if z:
                flags = "".join(k for k in "PBCD" if z["scores"][k] > 0.5)
                votes[i].append(flags if a < 0 else "")
                votes[j].append(flags if a > 0 else "")
        rows = {
            k: {
                "n": len(seq),
                "actions": "".join(
                    a for a in "PBCD" if 2 * sum(a in s for s in seq) > len(seq)
                ),
            }
            for k, seq in votes.items()
        }
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": cells,
                "rows": rows,
                "fits": fits,
                "examples": batch,
                "last": tape[cursor - 1]["origin"] if cursor else None,
            }
        )
    return tape


def parts(pairs, key):
    by = defaultdict(list)
    for h, y, s in pairs:
        by[h].append(s[key] - y)
    total = fmean(r for group in by.values() for r in group)
    between = within = 0
    for group in by.values():
        level = fmean(group)
        between += len(group) * (level - total) ** 2
        within += sum((r - level) ** 2 for r in group)
    return [total**2, between / len(pairs), within / len(pairs)]


def audit(tape, prior, start="", exclude=None, trained=False):
    keys = "PBCD" if trained else "qb0"
    series = {k: [] for k in keys}
    orders = {k: Counter() for k in keys}
    n = 0
    for w in tape:
        t = w["origin"]
        if t < start:
            continue
        scores = {(i, j): v for i, j, v in w["fits"]}
        items = []
        for i, j, info in prior[t][1]:
            if not info or exclude in (i, j):
                continue
            if trained:
                if not scores[i, j]:
                    continue
                values = scores[i, j]["scores"]
            else:
                values = {"q": Fraction(info["q"]), "b": Fraction(info["b"]), "0": 0}
            a, b = (w["cities"][k] for k in (i, j))
            items.append(
                (
                    a["forecast_sign"]["A"],
                    int(a["observed_sign"] * b["observed_sign"] < 0),
                    values,
                )
            )
        n += len(items)
        for k in keys:
            series[k].append(parts(items, k) if items else None)
            for h in (-1, 1):
                hit = [s[k] for side, y, s in items if side == h and y]
                miss = [s[k] for side, y, s in items if side == h and not y]
                orders[k].update(
                    "higher" if x > y else "lower" if x < y else "ties"
                    for x, y in product(hit, miss)
                )
    contrasts = {}
    for k in keys[1:]:
        delta = [
            [b - a for a, b in zip(u, v, strict=True)] if u else None
            for u, v in zip(series[keys[0]], series[k], strict=True)
        ]
        contrast = interval(delta)
        overall = interval([[sum(x), 0, 0] if x else None for x in delta])
        contrast["total_ci"] = [v[0] for v in overall["ci"]] if overall["ci"] else None
        contrasts[k] = contrast
    return {
        "n": n,
        "orders": orders,
        "contrasts": contrasts,
        "parts": {
            k: [fmean(x) for x in zip(*(v for v in seq if v), strict=True)]
            for k, seq in series.items()
        },
    }
