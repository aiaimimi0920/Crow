"""Compare paired forecast signs under shared rounding of overlapping targets."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from functools import cache
from math import fsum, prod

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_shockproof import floor_after_shocks

SCALE = 2000**6


def choose(leader, retained):
    s = direction(leader)
    if s * direction(retained) != -1:
        raise ValueError("expected opposite forecasts")
    limit = Fraction(100 * abs((2000 + s) ** 6 - SCALE), SCALE)
    return leader if abs(Fraction(str(leader))) > limit else retained


def label(ticks, mask):
    if len(ticks) != 6:
        raise ValueError("need six target months")
    value = prod(2 * x + (1 if mask & (32 >> j) else -1) for j, x in enumerate(ticks))
    return direction(100 * (value - SCALE) / SCALE)


def audit(rows, cal, clock):
    result = []
    seen = set()
    for r in rows:
        origin, city = r["origin"], r["city"]
        if (origin, city) in seen:
            raise ValueError("duplicate switch")
        seen.add((origin, city))
        leader, retained = r["L"], r["N"]
        k = choose(leader, retained)
        t = date.fromisoformat(origin).replace(day=1)
        months = [add_months(t, j) for j in range(1, 7)]
        w = clock[origin]
        days = [str(cal[m][0]) for m in months]
        if min(days) <= w["issued_on"] or max(days) != w["label_ready"]:
            raise ValueError("changed target timing")
        ticks = [cal[m][1][city] for m in months]
        value = (prod(ticks) - 10**18) / 10**16
        result.append(
            {
                "city": city,
                "origin": origin,
                "ticks": ticks,
                "L": leader,
                "N": retained,
                "K": k,
                "actual": value,
                "signs": [label(ticks, 0), direction(value), label(ticks, 63)],
            }
        )
    return result


def index(origin):
    return int(origin[:4]) * 12 + int(origin[5:7])


@cache
def outcomes(ticks):
    return tuple(label(ticks, mask) for mask in range(64))


def endpoint_path(rows, arm, sense):
    """Exact endpoint optimum. A six-month payoff only needs five previous bits."""
    if not rows:
        return 0, ""
    payoffs = {index(r["origin"]) + 6: r for r in rows}
    if len(payoffs) != len(rows) or len({r["city"] for r in rows}) != 1:
        raise ValueError("duplicate or mixed paths")
    states = {0: (0, "")}
    for m in range(min(payoffs) - 5, max(payoffs) + 1):
        r = payoffs.get(m)
        if r:
            labels = outcomes(tuple(r["ticks"]))
            scale = sense * direction(r[arm])
        nxt: dict[int, tuple[int, str]] = {}
        for last, (score, path) in states.items():
            for bit in (0, 1):
                mask = 2 * last + bit
                v = score + (scale * labels[mask] if r else 0)
                key = mask & 31
                if key not in nxt or nxt[key][0] < v:
                    nxt[key] = (v, path + str(bit))
        states = nxt
    best, bits = max(states.values())
    return sense * best, bits


def interval(rows, arm, clock):
    groups: dict[str, list] = defaultdict(list)
    total: np.ndarray = np.zeros((len(clock), 3), dtype=int)
    outside = np.zeros_like(total)
    for r in rows:
        if r[arm] == r["N"]:
            continue
        groups[r["city"]].append(r)
        i = clock[r["origin"]]
        s = direction(r[arm])
        gains = np.array(r["signs"][::s]) * s
        total[i] += gains
        if r["city"] != "北京":
            outside[i] += gains
    paths = {}
    for city, group in groups.items():
        paths[city] = {
            "first_origin": min(r["origin"] for r in group),
            "low": endpoint_path(group, arm, -1),
            "high": endpoint_path(group, arm, 1),
        }
    lo, nominal, hi = total.sum(axis=0).tolist()
    left, right = [sum(v[k][0] for v in paths.values()) for k in ("low", "high")]
    if not (lo <= left <= right <= hi and lo <= nominal <= hi):
        raise ValueError("inconsistent endpoint bounds")
    return {
        "outer": [lo, hi],
        "endpoint": [left, right],
        "exact": lo == left and right == hi,
        "nominal": nominal,
        "without_bj": outside.sum(axis=0).tolist(),
        "two_months": floor_after_shocks(total[:, :2]).astype(int).tolist(),
        "also_without_bj": floor_after_shocks(outside[:, :2]).astype(int).tolist(),
        "witnesses": paths,
    }


def summary(rows, prior, origins):
    clock = {t: i for i, t in enumerate(origins)}
    if any(index(t) != index(origins[0]) + i for i, t in enumerate(origins)):
        raise ValueError("need consecutive origins")
    data = [r for r in rows if r["origin"] in clock]
    l, k = [interval(data, a, clock) for a in "LK"]
    p = prior["pairs"]["L-N"]
    n, leader = [prior["scores"][a] for a in "NL"]
    if (
        len(data) != p["gained"] + p["lost"]
        or l["nominal"] != p["net"]
        or n["directional_n"] != leader["directional_n"]
    ):
        raise ValueError("baseline mismatch")
    delta = fsum(abs(r["K"] - r["actual"]) - abs(r["L"] - r["actual"]) for r in data)
    return {
        "n": p["n"],
        "N": n,
        "L": {**l, "hits": leader["hits"], "mae_pp": leader["mae_pp"]},
        "K": {
            **k,
            "hits": n["hits"] + k["nominal"],
            "mae_pp": leader["mae_pp"] + delta / p["n"],
        },
        "reverted": sum(r["K"] == r["N"] for r in data),
    }


def passes(x, core):
    k, l = x["K"], x["L"]
    return (
        k["hits"] > l["hits"]
        and k["mae_pp"] <= l["mae_pp"]
        and (
            not core or (k["outer"][0] > l["outer"][0] and k["also_without_bj"][0] > 0)
        )
    )
