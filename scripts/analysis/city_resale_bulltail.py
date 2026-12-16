"""Only earlier, unmodified forecasts may supply evidence for an extension."""

from math import prod
from statistics import median

from .city_direction import direction
from .city_resale_flatfill import history

ARMS = "PXRABCD"


def recent(hist, k):
    for age, row in enumerate(reversed(hist[-5:]), 1):
        sign = row["signs"][k]
        if sign < 0:
            continue
        if not sign or not row["rare"]:
            return None
        before = hist[-age - 1] if len(hist) > age else None
        return {
            "age": age,
            "end": row["month"],
            "twice": bool(before and before["rare"] and before["signs"][k] > 0),
        }
    return None


def evidence(ticks):
    bounds = {
        k: [prod(2 * x + h for x in v) for h in (-1, 1)] for k, v in ticks.items()
    }
    return {
        k: (
            v[-1] > 1000,
            bounds[k][0] > median(hi for j, (_, hi) in bounds.items() if j != k),
        )
        for k, v in ticks.items()
    }


def decide(l, old, empty, x, r):
    proposed = dict.fromkeys(ARMS, l)
    if direction(l) >= 0:
        return proposed
    twice = bool(old and old["twice"])
    base = empty and twice
    flags = {
        "P": base and x and r,
        "X": base and x,
        "R": base and r,
        "A": base,
        "B": empty and old and x and r,
        "C": twice and x and r,
        "D": empty and x and r,
    }
    for a, on in flags.items():
        if on:
            proposed[a] = -l / 2
    return proposed


def replay(seq, groups, cal, lag):
    tape = []
    histories: dict[str, list] = {k: [] for k in ("joint", "market16")}
    for i, w in enumerate(seq):
        dates = history(cal, w, lag)
        counts = {}
        cities = {}
        for name in ("primary",) if i < 19 else ("joint", "market16"):
            keys = groups[name]
            signs = {k: w["cities"][k]["forecast_sign"]["L"] for k in keys}
            n = counts[name] = sum(x > 0 for x in signs.values())
            active = i >= 19
            price = (
                evidence({k: [cal[d][1][k] for d in dates] for k in keys})
                if active
                else {}
            )
            for k in keys:
                c = w["cities"][k]
                fs = {a: c["forecast_pct"][a] for a in "NL"}
                old = recent(histories[name], k) if active and signs[k] < 0 else None
                x, r = price.get(k, (False, False))
                empty = active and not n
                fs.update(decide(fs["L"], old, empty, x, r))
                cities[k] = {
                    "forecast_pct": fs,
                    "forecast_sign": {a: direction(v) for a, v in fs.items()},
                    "observed_pct": c["observed_pct"],
                    "observed_sign": c["observed_sign"],
                    "old": old,
                    "empty": empty,
                    "up": x,
                    "relative": r,
                }
            if active:
                histories[name].append(
                    {"month": w["origin"], "signs": signs, "rare": 4 * n <= len(keys)}
                )
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "counts": counts,
                "cities": cities,
            }
        )
    return tape
