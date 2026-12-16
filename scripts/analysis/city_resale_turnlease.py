"""A non-recursive, single extension of repeated contrarian forecasts."""

from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_loadwave import segments
from .city_resale_yearmean import update


def side(x, sign):
    if len(x) != 6 or sign not in (-1, 1):
        raise ValueError("two quarters and one direction required")
    # For a bullish warning the contrary price move is a decline. Even the
    # upper endpoints of every constituent price must then imply a decline.
    return all(
        sign * (prod(2 * v + sign for v in q) - 2000**3) < 0 for q in (x[:3], x[3:])
    )


def ballots(cal, t, keys):
    m = date.fromisoformat(t).replace(day=1)
    months = [add_months(m, j) for j in range(-7, -1)]
    if not all(q in cal and cal[q][1].keys() >= set(keys) for q in months):
        return {}
    if any(str(cal[q][0]) >= t for q in months):
        raise ValueError("late release")
    raw = {k: [cal[q][1][k] for q in months] for k in keys}
    up = {k for k, x in raw.items() if side(x, 1)}
    down = {k for k, x in raw.items() if side(x, -1)}
    half = {k for k, x in raw.items() if prod(x) < 1000**6}

    def majority(k, pool):
        return 2 * (len(pool) - int(k in pool)) > len(keys) - 1

    return {
        k: {
            "P": k in up and majority(k, up),
            "A": max(x) < 1000 and majority(k, half),
            "B": k in up,
            "C": k in down and majority(k, down),
        }
        for k, x in raw.items()
    }


def decide(first, second, current, b):
    if not first or first != second or current != -second or not b:
        return ""
    picked = "".join(a for a in ("PAB" if second > 0 else "C") if b[a])
    if "P" in picked or "C" in picked:
        picked += "D"
    return picked


def replay(g, cal, lag):
    tape = []
    state = {}
    last = {}
    for i, w in enumerate(g["windows"]):
        history(cal, w, lag)
        t = w["origin"]
        m = date.fromisoformat(t).replace(day=1)
        if i and str(add_months(m, -1).replace(day=12)) != tape[-1]["origin"]:
            raise ValueError("non-consecutive origin")
        if str(cal[m][0]) <= w["issued_on"]:
            raise ValueError("first target already published")
        cells = {}
        for k, c in w["cities"].items():
            first, second = state.get(k, (0, 0))
            sign = c["forecast_sign"]["J"]
            actions = decide(first, second, sign, last.get(k))
            state[k] = (second, sign)
            if ("A" in actions) != ("P" in c["flags"] and second > 0):
                raise ValueError("different single extension")
            cells[k] = update(c, actions)
        tape.append({**w, "cities": cells})
        last = {}
        if i >= 19:
            for name in ("joint", "market16"):
                last.update(ballots(cal, t, g["groups"][name]))
    return tape


def outcomes(tape, cal):
    log = []
    for w in tape:
        m = date.fromisoformat(w["origin"]).replace(day=1)
        for k, c in w["cities"].items():
            flags = c["flags"]
            if not flags:
                continue
            f = c["forecast_pct"]
            sign = -c["forecast_sign"]["J"]
            ticks = [cal[add_months(m, j)][1][k] for j in range(1, 7)]
            y = prod(ticks) - 1000**6
            lo = sign * (prod(2 * v - sign for v in ticks) - 2000**6)
            if (y > 0) - (y < 0) != c["observed_sign"]:
                raise ValueError("changed outcome")
            d = abs(c["observed_pct"] + f["J"] / 2) - abs(c["observed_pct"] - f["J"])
            log.append(
                {
                    "origin": w["origin"],
                    "city": k,
                    "flags": flags,
                    "net": sign * c["observed_sign"],
                    "lower": (lo > 0) - (lo < 0),
                    "delta": d,
                }
            )
    return log


def effect(rows):
    periods, index = segments(r["origin"] for r in rows)
    gains = [0] * len(periods)
    for r in rows:
        gains[index[r["origin"]]] += r["net"]
    return {
        "n": len(rows),
        "gain": sum(r["net"] > 0 for r in rows),
        "net": sum(gains),
        "adverse": sum(r["lower"] for r in rows),
        "delta": sum(r["delta"] for r in rows),
        "periods": periods,
        "gains": gains,
        "drop": sum(gains) - max([0, *gains]),
    }


def audit(rows, keys, known):
    pool = [r for r in rows if r["city"] in keys]
    return {
        tag: {a: effect([r for r in group if a in r["flags"]]) for a in "PABCD"}
        for tag, group in {
            "all": pool,
            "outside": [r for r in pool if r["city"] not in known],
            "without_q4": [
                r for r in pool if not ("2024-10" <= r["origin"] < "2025-01")
            ],
        }.items()
    }
