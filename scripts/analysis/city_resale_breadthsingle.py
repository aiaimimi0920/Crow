"""Check one common half-tick shock at a time and audit support-cut feasibility."""

from collections import Counter
from datetime import date
from fractions import Fraction
from itertools import product
from math import fsum, prod

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction_metrics import error
from .city_resale_breadthstability import state
from .city_resale_shockproof import floor_after_shocks
from .city_resale_yearmean import update

SHIFTS = tuple(s for s in product((-1, 0, 1), repeat=3) if s.count(0) == 2)


def stable(rows, regions, h):
    def survives(omit):
        for j in (0, 1):
            triples = [
                r[3 * j : 3 * j + 3] for k, r in rows.items() if regions[k] != omit
            ]
            if not all(state(triples, h, s)[j] for s in SHIFTS):
                return False
        return True

    peers = {regions[k] for k in rows}
    return survives(None), sorted(p for p in peers if not survives(p))


def decide(single, dropped, crossed):
    both = single and not dropped
    return "".join(
        a
        for a, ok in zip(
            "PABCD",
            (both, not dropped, single, both and not crossed, True),
            strict=True,
        )
        if ok
    )


def replay(g, cal, lag, mapping):
    tape = []
    for w in g["windows"]:
        m = date.fromisoformat(w["reference_month"] + "-01")
        if m != add_months(date.fromisoformat(w["origin"]).replace(day=1), -lag):
            raise ValueError("incorrect reference month")
        tests = {}
        cells = {}
        for k, c in w["cities"].items():
            flags = ""
            key = c["support_key"]
            if "D" in c["flags"]:
                if key not in tests:
                    dates = [add_months(m, i) for i in range(-5, 1)]
                    if any(str(cal[q][0]) > w["issued_on"] for q in dates):
                        raise ValueError("future peer price")
                    rows = {
                        u: [cal[q][1][u] for q in dates]
                        for u in mapping
                        if mapping[u] != mapping[k]
                    }
                    tests[key] = stable(rows, mapping, c["forecast_sign"]["J"])
                single, failed = tests[key]
                flags = decide(single, w["stress"][key]["failed"], failed)
            cells[k] = {**update(c, flags), "support_key": key}
        tape.append({**w, "cities": cells, "single": tests})
    return tape


def action_rows(seq, members, cal):
    rows = []
    for i, w in enumerate(seq):
        for k in members:
            c = w["cities"][k]
            if "D" not in c["flags"]:
                continue
            h = c["forecast_sign"]["J"]
            proof = w["stress"][c["support_key"]]
            t = date.fromisoformat(w["origin"]).replace(day=1)
            ticks = [cal[add_months(t, j)][1][k] for j in range(1, 7)]
            target = prod(2 * x + h for x in ticks) - 2000**6
            rows.append(
                {
                    "key": (w["reference_month"], k),
                    "i": i,
                    "year": t.year,
                    "x": Fraction(*proof["provinces"]),
                    "y": Fraction(*proof["shifts"]),
                    "gain": -h * c["observed_sign"],
                    "delta": error(c, "D") - error(c, "J"),
                    "adverse": -h * ((target > 0) - (target < 0)),
                    "flags": c["flags"],
                }
            )
    return rows


def depth(selected, n):
    recent = [r for r in selected if r["i"] >= n - 70]
    if sum(r["gain"] for r in selected) <= 0 or sum(r["gain"] for r in recent) < 0:
        return 0
    if any(fsum(r["delta"] for r in subset) > 0 for subset in (selected, recent)):
        return 1
    years: Counter = Counter()
    due: dict[str, int] = {}
    spaced = 0
    for r in selected:
        years[r["year"]] += r["gain"]
        k = r["key"][1]
        if r["i"] >= due.get(k, 0):
            spaced += r["gain"]
            due[k] = r["i"] + 6
    if spaced <= 0:
        return 2
    if sum(sorted([0, 0, *years.values()])[:-2]) <= 0:
        return 3
    cities = sorted(due)
    gains = np.zeros((n, len(cities)))
    for r in selected:
        gains[r["i"], cities.index(r["key"][1])] = r["gain"]
    total = gains.sum(axis=1, keepdims=True)
    worst = floor_after_shocks(np.column_stack([total, total - gains]))
    return 4 + int(worst.min() > 0)


def feasibility(panels, expected):
    axes = [
        sorted({r[a] for _, rows in panels.values() for r in rows}) for a in ("x", "y")
    ]
    result = {}
    for name in ("all", "without_primary"):
        use = {k: v for k, v in panels.items() if name == "all" or k[1] != "primary"}
        cache: dict[tuple, int] = {}
        counts = [0] * 6
        unique: list[set] = [set() for _ in counts]
        for x, y in product(*axes):
            signatures = []
            limit = 5
            for k, (n, rows) in use.items():
                ids = tuple(
                    i for i, r in enumerate(rows) if r["x"] >= x and r["y"] >= y
                )
                signatures.append(ids)
                if (k, ids) not in cache:
                    cache[k, ids] = depth([rows[i] for i in ids], n)
                limit = min(limit, cache[k, ids])
            for j in range(limit + 1):
                counts[j] += 1
                unique[j].add(tuple(signatures))
        result[name] = {"pairs": counts, "distinct": [len(v) for v in unique]}
    if result["all"]["pairs"][:2] != [expected["pairs"], expected["common_positive"]]:
        raise ValueError("different historical cut search")
    return result
