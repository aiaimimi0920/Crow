"""Train only on the disjoint mature pool; require every leave-year-out fit."""

from collections import Counter
from decimal import Decimal
from itertools import combinations
from math import ceil, prod

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_lagfront import ceilings, month
from .city_resale_yearbase import rounded
from .city_resale_yearmean import estimates, series, update


def decile(values, k, j):
    t = values[k]
    return (
        5
        * sum(2 if j * (x - t) > 0 else int(x == t) for x in values.values())
        // len(values)
    )


def gap(panel, printed, tag, m, k):
    path = series(panel, m, k)
    baseline = (
        printed[m]["ticks"][tag][k] if m.year >= 2023 else rounded(estimates(path)[1])
    )
    return path[-1][1] - baseline


def features(w, m, keys, panels, printed):
    if m.year < 2013 or m.month < 3:
        return {}
    diffs = [
        {k: gap(panels[a], printed, a, m, k) for k in keys} for a in ("resale", "new")
    ]
    out = {}
    for k in keys:
        if k not in w["cities"]:
            continue
        f = w["cities"][k]["forecast_pct"]["J"]
        j = direction(f)
        if j:
            r, s = [decile(v, k, j) for v in diffs]
            out[k] = [ceil(abs(Decimal(str(f))) * 10), min(r, s), 0, r, s]
    return out


def frontier(grid):
    """Integer grids [year, rank, amplitude]. Column zero means never act."""
    if grid.shape[2] < 1 or grid[:, :, 0].any():
        raise ValueError("invalid zero bin")
    total = grid.sum(axis=0, keepdims=True)
    jobs = np.concatenate((total, total - grid), axis=0)
    state = np.zeros_like(jobs[:, 0])
    path = []
    for row in jobs.transpose(1, 0, 2):
        state = np.maximum.accumulate(state, axis=1) + row.cumsum(axis=1)
        path.append(state)
    cap: np.ndarray = np.full(len(jobs), jobs.shape[-1] - 1, dtype=int)
    sequence = []
    for row in reversed(path):
        feasible = np.arange(jobs.shape[-1]) <= cap[:, None]
        cap = np.where(feasible, row, np.iinfo(row.dtype).min).argmax(axis=1)
        sequence.append(cap)
    best = np.array(sequence[::-1]).T
    return best[0].tolist(), best.min(axis=0).tolist()


def fit(by_year):
    rules = {}
    for i, a in enumerate("PBCD", 1):
        dim = max((pt[0] for counts in by_year.values() for pt in counts), default=0)
        grid: np.ndarray = np.zeros((len(by_year), 10, dim + 1), dtype=np.int32)
        for t, counts in enumerate(by_year.values()):
            for pt, gain in counts.items():
                grid[t, pt[i], pt[0]] += gain
        raw, rules[a] = frontier(grid)
        if a == "P":
            rules["A"] = raw
    return rules


def apply(c, pt, rules):
    flags = ""
    if pt is not None:
        y, x, b, r, s = pt
        flags = "".join(
            a for a, n in zip("PABCD", (x, x, b, r, s), strict=True) if rules[a][n] >= y
        )
    return {**update(c, flags), "point": pt}


def mature(past, pools, groups, cal, records):
    e = month(past)
    days = [add_months(e, i) for i in range(1, 7)]
    for p, other in pools.items():
        cnt = records[p].setdefault(e.year, Counter())
        for k in groups[other]:
            c = past["cities"][k]
            if c["point"] is None:
                continue
            y = direction(prod(cal[d][1][k] for d in days) - 10**18)
            if y != c["observed_sign"]:
                raise ValueError("different label")
            cnt[tuple(c["point"])] -= y * c["forecast_sign"]["J"]


def replay(g, cal, lag, panels, printed):
    groups = g["groups"]
    pools = {"joint": "market16", "market16": "donors"}
    records: dict[str, dict] = {p: {} for p in pools}
    cursor = 19
    tape: list[dict] = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        if m.year >= 2013 and any(
            str(cal[m.replace(month=i)][0]) > w["issued_on"]
            for i in range(1, m.month + 1)
        ):
            raise ValueError("future input")
        while cursor < len(tape):
            past = tape[cursor]
            e = month(past)
            if add_months(e, 6) >= m:
                break
            if (
                max(str(cal[add_months(e, i)][0]) for i in range(1, 7))
                >= w["issued_on"]
            ):
                raise ValueError("future training")
            mature(past, pools, groups, cal, records)
            cursor += 1
        log: dict = {"last": tape[cursor - 1]["origin"] if cursor > 19 else None}
        cells = {}
        for p in pools:
            now = features(w, m, groups[p], panels, printed)
            rules = log[p] = fit(records[p])
            for k in groups[p]:
                if k in w["cities"]:
                    cells[k] = apply(w["cities"][k], now.get(k), rules)
        if cells.keys() != w["cities"].keys():
            raise ValueError("different city pool")
        tape.append({**w, "plans": log, "cities": cells})
    return tape


def audit(seq, keys):
    years = [w["origin"][:4] for w in seq]
    pairs = list(combinations(sorted(set(years)), 2))
    out: dict[str, dict] = {}
    for arm, index in (("P", 1), ("B", 2)):
        rows = []
        for i, w in enumerate(seq):
            for k in keys:
                c = w["cities"][k]
                if c["point"] is None:
                    continue
                j = c["forecast_sign"]["J"]
                rows.append(
                    (i, k, j, c["point"][index], c["point"][0], -j * c["observed_sign"])
                )
        keep = np.array(
            [[True] * len(rows)]
            + [[years[v[0]] not in p for v in rows] for p in pairs],
            dtype=bool,
        )
        out[arm] = {}
        for mode, split in (("single", False), ("split", True)):
            score, n = ceilings(rows, keep, split)
            q = int(score[1:].argmin())
            out[arm][mode] = {
                "net": int(score[0]),
                "actions": n,
                "after_years": int(score[q + 1]),
                "years": pairs[q],
            }
    return out


def check(z):
    p = z["all"]["added"]
    return p["P"]["net"] >= p["A"]["net"] and p["P"]["net"] > max(
        p[a]["net"] for a in "BCD"
    )
