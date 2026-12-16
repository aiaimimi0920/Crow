"""Separate city selection from the number of bullish calls."""

from collections import Counter
from fractions import Fraction
from math import prod

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_misscover import cover

ARMS = "PXQYD"


def extreme(data, side):
    pool = {
        k: side * (r["ticks"][-1] - 1000)
        for k, r in data.items()
        if direction(r["l"]) == -side
    }
    best = max(pool.values(), default=0)
    keys = [k for k, v in pool.items() if v == best]
    return keys[0] if best > 0 and len(keys) == 1 else None


def pair(data):
    a, b = extreme(data, 1), extreme(data, -1)
    if a is None or b is None:
        return None
    x, y = data[a], data[b]

    def q(r, h):
        return prod(2 * v + h for v in r["ticks"])

    quarter = q(x, -1) > q(y, 1)
    year = x["year"] > y["year"] + 1
    flags = {
        "X": True,
        "Q": quarter,
        "Y": year,
        "P": quarter and year,
        "D": q(x, 0) > q(y, 0) and x["year"] > y["year"],
    }
    return {"buy": a, "sell": b, "arms": "".join(k for k in ARMS if flags[k])}


def trade(data):
    move = pair(data)
    plans = {k: dict.fromkeys(ARMS, v["l"]) for k, v in data.items()}
    if move:
        for k in (move["buy"], move["sell"]):
            for a in move["arms"]:
                plans[k][a] *= -1
    ref = Counter(direction(v["l"]) for v in data.values())
    if any(Counter(direction(f[a]) for f in plans.values()) != ref for a in ARMS):
        raise ValueError("monthly quota changed")
    return plans, move


def project(c, options):
    fs = {a: c["forecast_pct"][a] for a in "NL"} | options
    return {
        "forecast_pct": fs,
        "forecast_sign": {a: direction(v) for a, v in fs.items()},
        "observed_pct": c["observed_pct"],
        "observed_sign": c["observed_sign"],
    }


def replay(seq, groups, cal, prices, lag):
    tape = []
    for i, w in enumerate(seq):
        dates = history(cal, w, lag)
        ticks = prices[w["reference_month"]]["ticks"]["resale"]
        data = {
            k: {
                "l": c["forecast_pct"]["L"],
                "ticks": [cal[d][1][k] for d in dates],
                "year": ticks[k][1],
            }
            for k, c in w["cities"].items()
        }
        pools = ("primary",) if i < 19 else ("joint", "market16", "other48")
        cities: dict[str, dict] = {}
        pairs = {}
        for name in pools:
            plans, pairs[name] = trade({k: data[k] for k in groups[name]})
            for k, options in plans.items():
                if name == "other48":
                    cities[k]["standalone"] = options
                    continue
                cities[k] = project(w["cities"][k], options)
        if i < 19:
            # The archival panel has 44 extra early rows, outside the decision pool.
            if len(data) != 48 or len(cities) != 4:
                raise ValueError("unexpected early panel")
            for k in sorted(data.keys() - cities.keys()):
                cities[k] = project(w["cities"][k], dict.fromkeys(ARMS, data[k]["l"]))
        if cities.keys() != data.keys():
            raise ValueError("missing cities")
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "pairs": pairs,
                "cities": cities,
            }
        )
    return tape


def quota(rows):
    # The zero forecasts are fixed in place, not included in the lottery.
    tally = Counter((c["forecast_sign"]["L"], c["observed_sign"]) for c in rows)
    bulls = sum(tally[1, y] for y in (-1, 0, 1))
    bears = sum(tally[-1, y] for y in (-1, 0, 1))
    up = tally[1, 1] + tally[-1, 1]
    down = tally[-1, -1] + tally[1, -1]
    hits = tally[1, 1] + tally[-1, -1]
    expected = (
        Fraction(bulls * up + bears * down, bulls + bears)
        if bulls + bears
        else Fraction()
    )
    best = min(up, bulls) + min(down, bears)
    gain = max(
        [0]
        + [y - z for y in (-1, 0, 1) if tally[-1, y] for z in (-1, 0, 1) if tally[1, z]]
    )
    return tally, expected - hits, best - hits, gain


def budget(seq):
    matrix: Counter[tuple[int, int]] = Counter()
    expected = Fraction()
    gains: Counter[str] = Counter()
    one: Counter[str] = Counter()
    no_bull = 0
    for w in seq:
        tally, random, upper, single = quota(w["cities"].values())
        matrix.update(tally)
        expected += random
        if upper:
            gains[w["origin"]] = upper
        if single:
            one[w["origin"]] = single
        if not any(tally[1, y] for y in (-1, 0, 1)):
            no_bull += tally[-1, 1]
    return {
        "matrix": [[matrix[x, y] for y in (-1, 0, 1)] for x in (-1, 0, 1)],
        "always_down": sum(matrix[x, -1] for x in (-1, 0, 1)),
        "misses_no_bull": no_bull,
        "random_delta": float(expected),
        "best": cover(gains),
        "one_pair": cover(one),
    }
