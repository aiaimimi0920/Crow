"""Count sector wins separately on positive and negative broad-index days."""

from bisect import bisect_left
from datetime import date
from itertools import pairwise
from math import prod

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_equity_source import CONFLICT, relative
from .city_paired_study import month_counts
from .city_resale_flatfill import history
from .city_resale_historyfloor import limits

ARMS = "PABCD"


def sign(value):
    return int(value > 0) - int(value < 0)


def split(points):
    if len(points) != 64:
        raise ValueError("need 63 trading returns")
    wins = {1: 0, -1: 0}
    size = {1: 0, -1: 0}
    for a, b in pairwise(points):
        side = sign(b[1] - a[1])
        if side:
            wins[side] += relative(a, b)
            size[side] += 1
    return {
        "U": sign(wins[1]),
        "D": sign(wins[-1]),
        "R": sign(points[-1][0] - points[0][0]),
        "X": relative(points[0], points[-1]),
        "votes": [wins[1], wins[-1]],
        "days": [size[1], size[-1]],
    }


def quote(quotes, issued):
    at = date.fromisoformat(issued)
    if at > quotes.dates[-1]:
        raise ValueError("price tape ended")
    end = bisect_left(quotes.dates, at)
    if end < 64:
        return None
    days = quotes.dates[end - 64 : end]
    base = split([quotes.daily[d] for d in days])
    alt = (
        split([quotes.monthly[d] if d == CONFLICT else quotes.daily[d] for d in days])
        if CONFLICT in days
        else base
    )
    return {"start": str(days[0]), "stop": str(days[-1]), "base": base, "alt": alt}


def local(rows, k):
    if any(k not in row for row in rows):
        return None
    return sign(prod(row[k] for row in rows[3:]) - prod(row[k] for row in rows[:3]))


def decide(j, change, q):
    if not j or change is None or q is None:
        return ""
    u, d, r, x = [q[a] == -j for a in "UDRX"]
    confirm = change == -j
    flags = (
        u and d and r and confirm,
        u and confirm,
        d and confirm,
        x and r and confirm,
        u and d and r,
        u and d,
        u or d,
    )
    return "".join(a for a, ok in zip(ARMS + "VW", flags, strict=True) if ok)


def update(c, change, info):
    f = {a: c["forecast_pct"][a] for a in "NLJ"}
    j = direction(f["J"])
    flags, alt = [decide(j, change, info[b] if info else None) for b in ("base", "alt")]
    f.update({a: -f["J"] / 2 if a in flags else f["J"] for a in ARMS})
    signs = {a: direction(v) for a, v in f.items()}
    if len(set(map(bool, signs.values()))) != 1:
        raise ValueError("changed coverage")
    return {
        **{a: c[a] for a in ("observed_pct", "observed_sign", "rank")},
        "forecast_pct": f,
        "forecast_sign": signs,
        "flags": flags,
        "alt": alt,
        "change": change,
    }


def replay(g, cal, lag, quotes):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        q = quote(quotes, w["issued_on"])
        months = [add_months(m, i) for i in range(-5, 1)]
        rows = []
        if months[0] >= min(cal):
            if any(str(cal[d][0]) > w["issued_on"] for d in months):
                raise ValueError("price unavailable")
            rows = [cal[d][1] for d in months]
        cells = {
            k: update(c, local(rows, k) if rows else None, q)
            for k, c in w["cities"].items()
        }
        tape.append({**w, "plans": {"equity": q}, "cities": cells})
    return tape


def scope(seq, members):
    days = tuple(w["origin"] for w in seq)
    draws = {str(q): month_counts(days, q) for q in (12, 24)}
    rows = [[w["cities"][k] for k in members] for w in seq]
    result = {}
    for a in ARMS + "VW":
        mask = np.asarray(
            [
                [
                    a in c["flags"]
                    and c["observed_sign"] * c["forecast_sign"]["J"] == -1
                    for c in line
                ]
                for line in rows
            ]
        )
        z = limits(days, mask, draws)
        z["actions"] = sum(a in c["flags"] for line in rows for c in line)
        z["conflicts"] = sum(
            (a in c["flags"]) != (a in c["alt"]) for line in rows for c in line
        )
        result[a] = z
    return result
