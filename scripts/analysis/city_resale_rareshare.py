"""Distinguish persistent rare upside from large gains in a rising market."""

from collections import Counter
from datetime import date
from fractions import Fraction
from math import prod

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_resale_flatfill import history
from .city_resale_yearmean import update

POOLS = ("joint", "market16")
COLUMNS = ("old", "new", "both", "plain", "unscaled")


def amounts(paths):
    if not paths or any(len(p) != 27 for p in paths.values()):
        raise ValueError("need 27 months")
    old, new, early, late, plain = (Counter() for _ in range(5))
    for i in range(27):
        prices = {k: v[i] for k, v in paths.items()}
        gains = {k: max(x - 1000, 0) for k, x in prices.items()}
        if i < 24:
            plain.update(gains)
        total = sum(gains.values())
        if not total or 2 * sum(x < 1000 for x in prices.values()) <= len(paths):
            continue
        (early if i < 24 else late).update(gains)
        (old if i < 24 else new).update(
            {k: Fraction(v, total) for k, v in gains.items()}
        )
    return {
        "old": old,
        "new": new,
        "plain": plain,
        "early": early,
        "late": late,
        "both": {k: old[k] * new[k] for k in paths},
        "unscaled": {k: early[k] * late[k] for k in paths},
    }


def winner(scores):
    top = max(scores.values(), default=0)
    if top <= 0:
        return None
    keys = [k for k, v in scores.items() if v == top]
    return keys[0] if len(keys) == 1 else None


def actions(paths, leaders, down):
    out = {}
    for k in down:
        if prod(paths[k][-3:]) <= 1000**3:
            continue
        a = k == leaders["new"]
        b = k == leaders["old"]
        c = k == leaders["early"] == leaders["late"]
        d = a and k == leaders["plain"]
        out[k] = "".join(
            arm for arm, yes in zip("PABCD", (a and b, a, b, c, d), strict=True) if yes
        )
    return out


def ranking(scores, labels):
    best = max(scores[k] for k in labels)
    tied = [y for k, y in labels.items() if scores[k] == best]
    levels: Counter = Counter()
    for k, y in labels.items():
        levels[scores[k]] += y
    balance = ceiling = 0
    for level in sorted(levels, reverse=True):
        balance += levels[level]
        ceiling = max(ceiling, balance)
    return [tied.count(1) / len(tied), ceiling]


def evaluate(w, cal, dates, members):
    down = [k for k in members if w["cities"][k]["forecast_sign"]["J"] < 0]
    if 2 * len(down) <= len(members):
        return {}, None
    if not all(m in cal and members <= cal[m][1].keys() for m in dates):
        if dates[0] >= date(2013, 1, 1):
            raise ValueError("incomplete price history")
        return {}, None
    paths = {k: [cal[m][1][k] for m in dates] for k in sorted(members)}
    x = amounts(paths)
    leaders = {a: winner(x[a]) for a in ("old", "new", "early", "late", "plain")}
    flags = actions(paths, leaders, down)
    # Nothing below feeds the flags. These are outcome-based diagnostics only.
    labels = {k: w["cities"][k]["observed_sign"] for k in down}
    n_up = list(labels.values()).count(1)
    return flags, {
        "leaders": leaders,
        "n": len(down),
        "rises": n_up,
        "uniform": n_up / len(down),
        "ranking": {a: ranking(x[a], labels) for a in COLUMNS},
    }


def replay(g, cal, lag):
    pools = {k: set(g["groups"][k]) for k in POOLS}
    if pools["joint"] & pools["market16"] or set().union(*pools.values()) & set(
        HOLDOUT_CITIES
    ):
        raise ValueError("invalid city pools")
    tape = []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        dates = [add_months(m, j) for j in range(-26, 1)]
        if any(str(cal[d][0]) > w["issued_on"] for d in dates if d in cal):
            raise ValueError("future price")
        flags, info = {}, {}
        if i >= 19:
            if set().union(*pools.values()) != w["cities"].keys():
                raise ValueError("changed city membership")
            for k, members in pools.items():
                choices, info[k] = evaluate(w, cal, dates, members)
                flags.update(choices)
        cells = {k: update(c, flags.get(k, "")) for k, c in w["cities"].items()}
        tape.append({**w, "cities": cells, "rare": info})
    return tape
