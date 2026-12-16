"""Estimate six-month residuals from previously settled, out-of-city declines."""

from collections import defaultdict
from datetime import date
from math import fsum, prod
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_direction import direction

ARMS = ("joint", "P", "B", "H", "S", "F")
SPEEDS = ("turn", "slower", "unclear")


def pace(ticks):
    if len(ticks) != 6:
        raise ValueError("two complete quarters required")
    upper = prod(2 * x + 1 for x in ticks[:3])
    lower = prod(2 * x - 1 for x in ticks[3:])
    if upper >= 2000**3:
        return None
    if lower > 2000**3:
        return "turn"
    return "slower" if lower > upper else "unclear"


def estimate(history, city, issued):
    monthly = defaultdict(list)
    cities = set()
    for ready, t, k, error in history:
        if k != city and ready < issued:
            monthly[t].append(error)
            cities.add(k)
    if min(len(monthly), len(cities)) < 6:
        return None
    return median(median(v) for v in monthly.values()), len(monthly), len(cities)


def adjust(x, delta, pooled):
    radius = abs(x) / 2

    def bound(d):
        return x + max(-radius, min(radius, d))

    p = bound(delta)
    return {
        "joint": x,
        "P": p,
        "B": bound(pooled),
        "H": x / 2,
        "S": min(x, p, key=abs),
        "F": x + delta,
    }


def replay(tape, stage, cal, truth, donors):
    history = defaultdict(list)
    rows = []
    lag = {"initial": 2, "revision": 1}[stage]
    for t, issued, cells in tape:
        month = date.fromisoformat(t).replace(day=1)
        active = t[:7] >= "2013-08"
        if active:
            path = [cal[add_months(month, i - lag)] for i in range(-5, 1)]
            if max(str(d) for d, _ in path) > issued or len(cells) != 68:
                raise ValueError("incomplete or unavailable six-month panel")
        ready = max(str(cal[add_months(month, j)][0]) for j in range(1, 7))
        for k, v in cells.items():
            x = v["joint"]
            side = direction(x)
            mode = pace([r[k] for _, r in path]) if active and side else None
            row = {
                "origin": t,
                "city": k,
                "speed": mode,
                "values": dict.fromkeys(ARMS, x),
            }
            if mode:
                obs = estimate(history[side, mode], k, issued)
                if obs is not None:
                    delta, n, c = obs
                    pooled, _, _ = estimate(history[side, None], k, issued)
                    row.update(
                        delta=delta,
                        pooled=pooled,
                        months=n,
                        cities=c,
                        values=adjust(x, delta, pooled),
                    )
                if k in donors:
                    for partition in (mode, None):
                        history[side, partition].append((ready, t, k, truth[t, k] - x))
            row["target"] = truth[t, k]
            rows.append(row)
    return rows


def summary(rows):
    z = {"n": len(rows), "supported": sum("delta" in r for r in rows)}
    for arm in ARMS:
        pairs = [(r["values"][arm], r["target"]) for r in rows]
        z[arm] = {
            "hits": sum(direction(x) == direction(y) for x, y in pairs),
            "coverage": sum(direction(x) != 0 for x, _ in pairs),
            "mae": fsum(abs(x - y) for x, y in pairs) / len(rows) if rows else None,
            "moves": sum(r["values"][arm] != r["values"]["joint"] for r in rows),
        }
    return z


def stress(rows):
    cities = defaultdict(list)
    months = defaultdict(list)
    for r in rows:
        v, y = r["values"], r["target"]
        hit_gain = int(direction(v["F"]) == direction(y)) - int(
            direction(v["joint"]) == direction(y)
        )
        gains = abs(y - v["joint"]) - abs(y - v["P"]), hit_gain
        cities[r["city"]].append(gains)
        months[r["origin"]].append(gains)

    def worst(i):
        by_month = [fsum(g[i] for g in block) for _, block in sorted(months.items())]
        total = fsum(by_month)
        return {
            "drop_city": total
            - max(fsum(g[i] for g in block) for block in cities.values()),
            "drop_year": total
            - max(fsum(by_month[j : j + 12]) for j in range(len(by_month) - 11)),
        }

    return {"P": worst(0), "F": worst(1)}


def report(rows, ref):
    supported = [r for r in rows if "delta" in r]
    tags = {
        "all": rows,
        "recent": [r for r in rows if r["origin"][:7] >= "2020-07"],
        "early": [r for r in rows if r["origin"][:4] < "2020"],
        "shock": [r for r in rows if "2020" <= r["origin"][:4] < "2022"],
        "late": [r for r in rows if r["origin"][:4] >= "2022"],
        "opposite": [
            r
            for r in rows
            if direction(r["values"]["joint"]) * direction(r["target"]) < 0
        ],
        **{m: [r for r in supported if r["speed"] == m] for m in SPEEDS},
    }
    q = {tag: summary(batch) for tag, batch in tags.items()}
    for tag in ("all", "recent"):
        if q[tag]["n"] != ref[tag]["n"] or any(
            q[tag]["joint"][k] != v for k, v in ref[tag]["base"].items()
        ):
            raise ValueError("changed joint baseline")
    q["stress"] = stress(rows)
    q["ledger"] = supported
    q["eligible"] = sum(bool(r["speed"]) for r in rows)
    return q


def checks(q):
    z = q["all"]
    base = z["joint"]
    return {
        "P": z["P"]["mae"] < min(z[a]["mae"] for a in ("joint", "B", "H"))
        and min(q["stress"]["P"].values()) > 0
        and all(
            q[tag]["P"]["mae"] <= q[tag]["joint"]["mae"]
            for tag in ("recent", "early", "shock", "late", "opposite")
        ),
        "F": z["F"]["hits"] > base["hits"]
        and z["F"]["coverage"] >= base["coverage"]
        and z["F"]["mae"] <= base["mae"]
        and min(q["stress"]["F"].values()) > 0,
    }
