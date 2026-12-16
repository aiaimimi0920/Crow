"""Stress in a new buyer's fixed-term payment relative to reported income."""

from datetime import date
from fractions import Fraction
from functools import cache
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_paystress_source import IMPLICIT, SPLIT

ARMS = "PTCRVDU"
EXCLUDE = (*IMPLICIT, SPLIT)


@cache
def annuity(half_bp, years):
    # r(1+r)^n / ((1+r)^n - 1), with monthly r in half basis points.
    if half_bp <= 0 or years <= 0:
        raise ValueError("invalid mortgage")
    months = 12 * years
    x = (240000 + half_bp) ** months
    return Fraction(half_bp * x, 240000 * (x - 240000**months))


@cache
def hurdle(current, previous, growth, years, guard):
    # Price growth needed to exceed income after the change in interest.
    digits = len(growth.partition(".")[2])
    income = 1 + (Fraction(growth) + Fraction(guard, 2 * 10**digits)) / 100
    return (
        income
        * annuity(2 * previous + guard, years)
        / annuity(2 * current - guard, years)
    )


def select(rates, origin, issued):
    t = date.fromisoformat(origin).replace(day=1)
    earliest = add_months(t, -4)
    m = max(
        (d for d, r in rates.items() if earliest <= d < t and r["strict"] < issued),
        default=None,
    )
    if m is None:
        return None
    now = rates[m]
    prev = rates.get(add_months(m, -12))
    if not prev or prev["strict"] >= issued or not now.get("income"):
        return None
    q = now["quarter"]
    scope = "urban" if q <= "2017Q2" else "national"
    return {
        "quarter": q,
        "previous": prev["quarter"],
        "by": max(now["strict"], prev["strict"]),
        "bp": now["bp"],
        "old_bp": prev["bp"],
        "scope": scope,
        "growth": {k: r["nominal_pct"] for k, r in now["income"].items()},
    }


def thresholds(ticks, info, scope):
    current, prior = info["bp"], info["old_bp"]
    growth = info["growth"][scope]
    worst = Fraction(prod(2 * v - 1 for v in ticks), 2000**12)
    centre = Fraction(prod(ticks), 1000**12)
    threshold = hurdle(current, prior, growth, 20, 1)
    return {
        "P": worst > threshold,
        "T": worst > hurdle(current, prior, growth, 30, 1),
        "C": worst
        > 1
        + (Fraction(growth) + Fraction(1, 2 * 10 ** len(growth.partition(".")[2])))
        / 100,
        "R": current - prior > 1,
        "V": centre > hurdle(current, prior, growth, 20, 0),
        "U": True,
    }


def predict(l, slow, ticks, info):
    flags = dict.fromkeys(ARMS, False)
    separate = {}
    if ticks is not None:
        if len(ticks) != 12 or not info:
            raise ValueError("unpaired annual change")
        for scope in info["growth"]:
            views = thresholds(ticks, info, scope)
            separate[scope] = slow and views["P"]
            if scope == info["scope"]:
                flags.update({k: slow and v for k, v in views.items()}, D=views["P"])
    f = {a: -l / 2 if v else l for a, v in flags.items()}
    return f, separate


def replay(seq, cal, lag, rates):
    tape = []
    for w in seq:
        keys = {k: w[k] for k in ("origin", "issued_on", "reference_month")}
        m = history(cal, keys, lag)[-1]
        dates = [add_months(m, j) for j in range(-11, 1)]
        info = select(rates, w["origin"], w["issued_on"])
        if dates[0] >= min(cal) and any(str(cal[d][0]) > w["issued_on"] for d in dates):
            raise ValueError("unpublished price")
        cells = {}
        for k, c in w["cities"].items():
            f = {a: c["forecast_pct"][a] for a in "NL"}
            ticks = None
            if c["eligible"] and info and dates[0] >= min(cal):
                if all(k in cal[d][1] for d in dates):
                    ticks = [cal[d][1][k] for d in dates]
                elif dates[0] >= date(2013, 1, 1):
                    raise ValueError("missing annual price")
            overlay, separate = predict(f["L"], c["slow"], ticks, info)
            f.update(overlay)
            signs = {a: direction(v) for a, v in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("coverage drift")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "eligible": ticks is not None and c["slow"],
                "still_up": ticks is not None,
                "separate": separate,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        tape.append({**keys, "report": info, "cities": cells})
    return tape
