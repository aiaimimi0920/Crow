"""Test same-city new-home innovations, separating bridge and target returns."""

from datetime import date
from itertools import combinations
from math import fsum

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathmix import interval
from .city_resale_votetwin import CLOCK


def shock(resale, new):
    # Rows 1..24 train; row 25 is new. Centering leaves the intercept unpenalized.
    x = np.column_stack((resale[1:], new[:-1]))
    y = np.asarray(new[1:-1])
    centered = x - x[:-1].mean(axis=0)
    train = centered[:-1]
    target = y - y.mean()
    slope = np.linalg.solve(train.T @ train + np.eye(2), train.T @ target)
    residual = target - train @ slope
    return {
        "raw": new[-1],
        "e": round(float(new[-1] - y.mean() - centered[-1] @ slope), 10),
        "s": round(float(np.sqrt(np.mean(residual**2))), 10),
    }


def decision(a, now, prior):
    h = direction(a)
    cut = round(abs(a) * 10 / 6, 10)

    def strong(x, value, side):
        return side * x["raw"] > 0 and side * value > max(cut, x["s"])

    flags = {
        "P": strong(now, now["e"], -h),
        "B": strong(now, now["raw"], -h),
        "C": strong(prior, prior["e"], -h),
        "D": strong(now, now["e"], h),
    }
    return {
        "actions": "".join(a for a, yes in flags.items() if yes),
        "now": now,
        "prior": prior,
        "a": a,
    }


def predict(calls, book, cal, m, issued):
    days = [add_months(m, j) for j in range(-26, 1)]
    if days[0] < min(book):
        return {}
    if any(
        book[d]["public_by_day"] != str(cal[d][0]) or str(cal[d][0]) > issued
        for d in days
    ):
        raise ValueError("unavailable price release")
    rows = {}
    for k, a in calls.items():
        if not direction(a):
            continue
        r = [cal[d][1][k] - 1000 for d in days]
        n = [book[d]["ticks"][k][0] - 1000 for d in days]
        rows[k] = decision(a, shock(r[1:], n[1:]), shock(r[:-1], n[:-1]))
    return rows


def replay(g, cal, books, lag):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        rows = {}
        for book in books:
            calls = (
                {
                    k: c["forecast_pct"]["A"]
                    for k, c in w["cities"].items()
                    if k in book[m]["ticks"]
                }
                if m >= min(book)
                else {}
            )
            if rows.keys() & calls.keys():
                raise ValueError("duplicate cities")
            rows.update(predict(calls, book, cal, m, w["issued_on"]))
        if rows and rows.keys() != {
            k for k, c in w["cities"].items() if c["forecast_sign"]["A"]
        }:
            raise ValueError("incomplete shock panel")
        cells = {}
        for k, c in w["cities"].items():
            info = rows.get(k)
            cells[k] = apply(c, info if info and info["actions"] else None)
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows})
    return tape


def risks(row):
    h = direction(row["a"])
    return (
        -h * row["now"]["e"],
        -h * row["now"]["raw"],
        -h * row["prior"]["e"],
        -abs(row["a"]),
    )


def paired(rows, actual):
    wins = []
    for i, j in combinations(rows, 2):
        a, b = rows[i]["a"], rows[j]["a"]
        h = direction(a)
        if (
            h != direction(b)
            or round(abs(a - b), 10) > 0.1
            or actual[i] * actual[j] != -1
        ):
            continue
        left, right = (i, j) if actual[i] == -h else (j, i)
        wins.append(
            [
                1 if x > y else 0 if x < y else 0.5
                for x, y in zip(risks(rows[left]), risks(rows[right]), strict=True)
            ]
        )
    return wins


def ranking(months):
    active = [v for v in months if v]
    avg = {
        a: fsum(fsum(p[j] for p in v) / len(v) for v in active) / len(active)
        if active
        else None
        for j, a in enumerate(("P", "B", "C", "small"))
    }
    diff = [[fsum(p[0] - p[3] for p in v) / len(v)] if v else [] for v in months]
    return {
        "pairs": sum(map(len, months)),
        "months": len(active),
        "accuracy": avg,
        "interval": {str(n): interval(diff, n) for n in (12, 24)},
    }


def audit(tape, keys, cal):
    motions = {a: {"n": 0, "saved": 0, "wrong": 0, "next_opposite": 0} for a in "PBCD"}
    months = {"next": [], "target": []}
    count = 0
    for w in tape[-156:]:
        m = date.fromisoformat(w["reference_month"] + "-01")
        next_day, ticks = cal[add_months(m, 1)]
        if str(next_day) <= w["issued_on"]:
            raise ValueError("not a future release")
        rows = {k: w["rows"][k] for k in keys if k in w["rows"]}
        count += len(rows)
        bridge = {k: direction(ticks[k] - 1000) for k in rows}
        target = {k: w["cities"][k]["observed_sign"] for k in rows}
        for k, r in rows.items():
            h = direction(r["a"])
            for arm in r["actions"]:
                t = motions[arm]
                t["n"] += 1
                t["saved"] += int(target[k] == -h)
                t["wrong"] += int(target[k] == h)
                t["next_opposite"] += int(bridge[k] == -h)
        months["next"].append(paired(rows, bridge))
        months["target"].append(paired(rows, target))
    return {
        "scored": count,
        "actions": motions,
        **{k: ranking(v) for k, v in months.items()},
    }
