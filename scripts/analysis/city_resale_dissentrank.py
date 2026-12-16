"""Use split-year relative strength instead of time since a majority switch."""

from collections import defaultdict
from fractions import Fraction
from math import prod

from . import city_resale_dissentage as age
from .city_resale_flatfill import history
from .city_resale_tailfade import panel
from .city_resale_tailout import period
from .city_resale_tailturn import POOLS
from .city_resale_yearmean import update


def bands(ticks):
    if len(ticks) != 12:
        raise ValueError("two half years required")
    return [
        [prod(2 * x + b for x in half) for b in (-1, 0, 1)]
        for half in (ticks[:6], ticks[6:])
    ]


def strength(k, pools, data, shift):
    out = []
    for i, half in enumerate(data[k]):
        v = half[1 + shift]
        out.append(
            min(
                Fraction(
                    sum(v > data[j][i][1 - shift] for j in pool - {k}), len(pool - {k})
                )
                for pool in pools
            )
        )
    return out


def decision(k, pools, data, h):
    # For bearish corrections test the city's upper rank; for upside use the lower rank.
    rank = strength(k, pools, data, 0)
    conservative = strength(k, pools, data, h)

    def eligible(values):
        return max(values) <= Fraction(1, 2) if h == 1 else min(values) > Fraction(3, 4)

    flags = ""
    if eligible(rank):
        flags = "PB" if h == 1 else "PC"
    if eligible(conservative):
        if not flags:
            raise ValueError("non-monotone rank envelope")
        flags += "D"
    return {
        "actions": flags,
        "ranks": [str(x) for x in rank],
        "adverse_ranks": [str(x) for x in conservative],
    }


def replay(g, cal, lag):
    pools = [set(g["groups"][key]) for key in POOLS]
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        has = any(c["dissent_age"] for c in w["cities"].values())
        raw = panel(cal, m, 12, set.union(*pools)) if has else None
        data = {j: bands(x) for j, x in raw.items()} if raw else {}
        cells = {}
        for k, c in w["cities"].items():
            old = c["dissent_age"]
            f = c["forecast_pct"]
            flags = "PABCD" if f["A"] != f["J"] else ""
            info = None
            if old and data:
                z = decision(k, pools, data, c["forecast_sign"]["A"])
                info = dict(old, parent_actions=old["actions"], **z)
                flags = info["actions"]
            r = update(c, flags)
            if r["forecast_pct"]["A"] != f["A"]:
                raise ValueError("changed original forecast")
            cells[k] = dict(r, dissent_age=info, rank_missing=bool(old and not data))
        tape.append({**w, "cities": cells})
    return tape


def frontier(groups, h):
    changes = defaultdict(lambda: [0] * len(groups))
    for i, rows in enumerate(groups):
        for r in rows:
            if r["h"] != h or period(r["origin"]) == "overlap":
                continue
            rank = list(map(Fraction, r["ranks"]))
            cut = max(rank) if h == 1 else min(rank)
            changes[cut][i] += r["net"]
    path = [[0] * len(groups)]
    for cut in sorted(changes, reverse=h < 0):
        path.append([x + y for x, y in zip(path[-1], changes[cut], strict=True)])
    return path


def ceiling(groups):
    a, b = (frontier(groups, h) for h in (1, -1))
    return {
        "B": max(map(min, a)),
        "C": max(map(min, b)),
        "joint": max(
            min(u + v for u, v in zip(x, y, strict=True)) for x in a for y in b
        ),
        "levels": [len(a) - 1, len(b) - 1],
    }


def audit(seq, members, cal):
    out = age.audit(seq, members, cal)
    rows = out["ledger"]
    out["missing"] = sum(w["cities"][k]["rank_missing"] for w in seq for k in members)
    out["post_hoc"] = ceiling([rows])
    out["clean"]["outside_early"] = sum(
        r["net"]
        for r in rows
        if "P" in r["actions"]
        and period(r["origin"]) != "overlap"
        and not (r["start"][:4] in ("2014", "2021") and r["age"] <= 3)
    )
    return out
