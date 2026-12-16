"""Forward-only hurdle crossings. Protection for every published last digit."""

from fractions import Fraction
from math import ceil, floor, prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_mortgagecost import snapshot

ARMS = "PYQDVFB"


def annualized(ticks, h):
    if len(ticks) != 3:
        raise ValueError("quarter required")
    growth = Fraction(prod(2 * v + h for v in ticks), 2000**3)
    return 10000 * (growth**4 - 1)


def crossing(old, now, ticks, bp, prior):
    # Units: 1 bp. Each price index tick represents 10 bp.
    peak = 10 * (old - 1000)
    current = 10 * (now - 1000)
    before = peak - 5
    after = current + 5
    quarter = annualized(ticks, 1)
    low = floor(max(after, quarter) + Fraction(1, 2)) + 1
    high = ceil(before - Fraction(1, 2)) - 1

    def reaches(b):
        return b is not None and low <= b <= high

    flags = {
        "P": reaches(bp),
        "Y": before > bp + 0.5 and after < bp - 0.5,
        "Q": before > bp + 0.5 and quarter < bp - 0.5,
        "D": max(after, quarter) < before,
        "V": peak > bp > max(current, annualized(ticks, 0)),
        "F": reaches(500),
        "B": reaches(prior),
    }
    if flags["P"] != (flags["Y"] and flags["Q"]) or (flags["P"] and not flags["D"]):
        raise ValueError("inconsistent hurdle")
    return flags, ([low, high] if low <= high else None)


def overlay(l, prices, rate):
    f = dict.fromkeys(ARMS, l)
    if direction(l) <= 0 or not prices or not rate:
        return f, None, False
    month, year = prices[-1][:2]
    if min(month, year) <= 1000:
        return f, None, False
    prior = rate["year"]
    signals, span = crossing(
        prices[0][1],
        year,
        [v[0] for v in prices[1:]],
        rate["bp"],
        prior["bp"] if prior else None,
    )
    for a, on in signals.items():
        if on:
            f[a] = -l / 2
    return f, span, True


def replay(seq, cal, books, series, lag):
    tape = []
    for w in seq:
        quarter = history(cal, w, lag)
        dates = [add_months(quarter[-1], -3), *quarter]
        actual = w["issued_on"]
        rate = snapshot(series, w["origin"], actual, "strict")
        rows = [books[str(d)[:7]] for d in dates if d >= min(cal)]
        if any(r["public_by_day"] > actual for r in rows):
            raise ValueError("unpublished price")
        cities = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NL"}
            prices = [
                b["ticks"]["resale"][k] for b in rows if k in b["ticks"]["resale"]
            ]
            delta, span, active = overlay(
                f["L"], prices if len(prices) == 4 else None, rate
            )
            f.update(delta)
            signs = {a: direction(v) for a, v in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("coverage drift")
            cities[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "eligible": signs["D"] != signs["L"],
                "active": active,
                "span": span,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "rate": rate,
                "cities": cities,
            }
        )
    return tape
