"""Event-local scoring and exact, same-month no-replacement comparators."""

import json
from bisect import bisect_right
from collections import defaultdict
from datetime import date
from decimal import Decimal
from itertools import combinations, product
from math import fsum
from statistics import mean

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import scores
from .city_resale_deedopen import GROUPS, peers, timing
from .run_city_regime import _verified

SHEET = "docs/analysis/six-month/CITY_RESALE_DEEDDEPTH_SOURCES_20261216.json"
DIGEST = "8d9eb3bdaca4e9923467ffccb703bd7ccbd1e652ecd75ce0ad70b24690994c88"


def events(doc, first):
    extra = json.loads(_verified(ROOT / SHEET, DIGEST))
    doc["sources"][SHEET] = DIGEST
    if len(extra) != 9 or {r["city"] for r in extra} & {r["city"] for r in first}:
        raise ValueError("unmatched transfer")
    if any(r["years"] or r["kind"] not in ("open", "shift") for r in extra):
        raise ValueError("expected relaxation")
    return first + extra


def forecast(x):
    return {
        "A": x,
        "P": -x / 2 if x > 0 else 1.5 * x,
        "B": -x / 2 if x > 0 else x,
        "D": 1.5 * x if x < 0 else x,
    }


def impact(c):
    f = c["forecast_pct"]["A"]
    y = c["observed_pct"]
    return abs(forecast(f)["P"] - y) - abs(f - y)


def exact(c):
    # Decimal spellings as recorded in the archive; no float tie tolerance.
    f, y = (
        Decimal(str(v)) * 10**20 for v in (c["forecast_pct"]["A"], c["observed_pct"])
    )
    if f != int(f) or y != int(y):
        raise ValueError("review panel precision")
    x, t = int(f), int(y)
    return abs((-x if x > 0 else 3 * x) - 2 * t) - 2 * abs(x - t)


def allocation(choices, target):
    if any(not opts for opts in choices):
        return None
    left, right = [], []
    sizes = [1, 1]
    for opts in sorted(choices, key=len, reverse=True):
        side = int(sizes[0] > sizes[1])
        (left, right)[side].append(opts)
        sizes[side] *= len(opts)
    if sizes[0] > sizes[1]:
        left, right = right, left
    small = sorted(map(sum, product(*left)))
    below = sum(bisect_right(small, target - sum(x)) for x in product(*right))
    return {"at_most": below, "total": sizes[0] * sizes[1]}


def alternatives(windows, plan, group):
    choices = []
    target = 0
    for t, batch in plan.items():
        cells = windows[t]["cities"]
        for h in (-1, 0, 1):
            eligible = [k for k in group if cells[k]["forecast_sign"]["A"] == h]
            picked = [k for k in eligible if k in batch and batch[k] != "relief"]
            if not picked:
                continue
            pool = [exact(cells[k]) for k in eligible if k not in batch]
            choices.append([sum(x) for x in combinations(pool, len(picked))])
            target += sum(exact(cells[k]) for k in picked)
    return allocation(choices, target) if choices else None


def collect(g, items, lag):
    plan = defaultdict(dict)
    for r in items:
        ((t, arm),) = timing(r, g["windows"], lag)
        k = r["city"]
        if arm != "C" or k in plan[t]:
            raise ValueError("repeated or invalid restriction change")
        plan[t][k] = r["kind"]
    return dict(plan)


def row(windows, t, k, batch, group):
    cells = windows[t]["cities"]
    near = peers(cells, group, batch, k)
    c = cells[k]
    f = c["forecast_pct"]["A"]
    y = c["observed_pct"]
    earlier = str(add_months(date.fromisoformat(t), -6))
    return {
        "origin": t,
        "city": k,
        "kind": batch[k],
        "forecast": f,
        "actual": y,
        "net": int(direction(forecast(f)["P"]) == direction(y))
        - int(direction(f) == direction(y)),
        "delta": impact(c),
        "prior": impact(windows[earlier]["cities"][k]),
        "controls": near,
        "matched": mean(impact(cells[x]) for x in near) if len(near) == 3 else None,
    }


def describe(rows):
    by_month = defaultdict(list)
    differences = defaultdict(list)
    for r in rows:
        t = r["origin"]
        by_month[t].append(r["delta"])
        if r["matched"] is not None:
            differences[t].append(r["delta"] - r["matched"])
    total = fsum(r["delta"] for r in rows)
    return {
        "n": len(rows),
        "months": len(by_month),
        "net": sum(r["net"] for r in rows),
        "delta": total,
        "prior": fsum(r["prior"] for r in rows),
        "drop_best": total - min((fsum(v) for v in by_month.values()), default=0),
        "matched_months": len(differences),
        "premium": mean(mean(v) for v in differences.values()) if differences else None,
    }


def report(g, plan):
    windows = {w["origin"]: w for w in g["windows"]}
    result = {}
    for name in GROUPS:
        members = g["groups"][name]
        rows = [
            row(windows, t, k, batch, members)
            for t, batch in sorted(plan.items())
            for k in sorted(batch)
            if k in members
        ]
        new = [r for r in rows if r["kind"] != "relief"]
        report = result[name] = {
            "rows": rows,
            "original": describe([r for r in rows if r["kind"] == "relief"]),
            "transfer": describe(new),
            "open": describe([r for r in new if r["kind"] == "open"]),
            "alternatives": alternatives(windows, plan, members),
        }
        for period, skip in (("all", 0 if name == "primary" else 19), ("recent", 105)):
            cells = []
            for w in g["windows"][skip:]:
                for k in members:
                    c = w["cities"][k]
                    x = c["forecast_pct"]["A"]
                    v = (
                        forecast(x)
                        if k in plan.get(w["origin"], {})
                        else dict.fromkeys("APBD", x)
                    )
                    cells.append(
                        {
                            "forecast_pct": v,
                            "forecast_sign": {a: direction(f) for a, f in v.items()},
                            "observed_sign": c["observed_sign"],
                            "observed_pct": c["observed_pct"],
                        }
                    )
            report[period] = {a: scores(cells, a) for a in "APBD"}
    return result
