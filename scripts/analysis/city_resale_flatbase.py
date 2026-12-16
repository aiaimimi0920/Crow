"""Fixed-base confirmation of flat prints and a separate endpoint audit."""

from collections import Counter
from datetime import date
from itertools import pairwise
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import changed, stress


def consistent(left, right, ticks):
    """Do the base-ratio and compounded M/M closed rounding intervals overlap?"""
    scale = 2000 ** len(ticks)
    return (2 * left - 1) * prod(2 * x - 1 for x in ticks) <= (
        2 * right + 1
    ) * scale and (2 * left + 1) * prod(2 * x + 1 for x in ticks) >= (
        2 * right - 1
    ) * scale


def levels(base, city, days, available):
    series = []
    year = None
    for day in days:
        entry = base.get(str(day)[:7])
        if entry is None or city not in entry[2]:
            return None
        current, published, values = entry
        if published > available:
            raise ValueError("unpublished fixed base")
        if year is not None and current != year:
            return None
        year = current
        series.append(values[city])
    return series


def decide(monthly, base, city, m, issued, prior):
    days = [add_months(m, i) for i in range(-3, 1)]
    if any(
        str(monthly[q][0]) > issued or monthly[q][1][city] != 1000 for q in days[1:]
    ):
        raise ValueError("not a published flat sequence")
    x = levels(base, city, days, issued)
    calls = dict.fromkeys("LPCA", 0.0)
    ok = None
    if x:
        ok = all(consistent(l, r, [1000]) for l, r in pairwise(x))
        delta = x[-1] - x[0]
        calls["C"] = 100 * delta / x[0]
        if abs(delta) > 1:
            calls["P"] = calls["C"]
            if ok:
                calls["A"] = calls["P"]
    calls["R"] = prior
    for arm, test in (("V", "P"), ("W", "C")):
        calls[arm] = 0.0 if prior * calls[test] < 0 else prior
    return {
        "levels": x,
        "consistent": ok,
        "forecast_pct": calls,
        "forecast_sign": {k: direction(v) for k, v in calls.items()},
    }


def endpoint(monthly, base, city, origin, issued):
    days = [add_months(origin, j) for j in range(7)]
    dates = [str(monthly[q][0]) for q in days[1:]]
    if min(dates) <= issued:
        raise ValueError("target overlaps issue")
    ticks = [monthly[q][1][city] for q in days[1:]]
    y = (prod(ticks) - 10**18) / 10**16
    x = levels(base, city, [days[0], days[-1]], max(dates))
    if not x:
        return y, None
    return y, {
        "levels": x,
        "sign": direction(x[-1] - x[0]),
        "robust": abs(x[-1] - x[0]) > 1,
        "consistent": consistent(x[0], x[1], ticks),
    }


def replay(tape, monthly, base):
    result = []
    for r in tape:
        city = r["city"]
        m = date.fromisoformat(r["reference_month"] + "-01")
        t = date.fromisoformat(r["origin"]).replace(day=1)
        at = r["issued_on"]
        if r["forecast_pct"]["L"] or m not in (add_months(t, -2), add_months(t, -1)):
            raise ValueError("not a flat opportunity")
        action = decide(monthly, base, city, m, at, r["forecast_pct"]["P"])
        y, check = endpoint(monthly, base, city, t, at)
        if abs(y - r["observed_pct"]) > 1e-10 or direction(y) != r["observed_sign"]:
            raise ValueError("changed target")
        result.append(
            {
                **action,
                "city": city,
                "origin": r["origin"],
                "issued_on": at,
                "reference_month": r["reference_month"],
                "evidence": r["evidence"],
                "endpoint": check,
                "observed_pct": y,
                "observed_sign": direction(y),
            }
        )
    return result


def study(rows):
    available = [r for r in rows if r["levels"]]
    audited = [r for r in rows if r["endpoint"]]
    results = {a: stress(changed(rows, a), a) for a in "PCARVW"}
    return {
        "ledger": rows,
        "fills": results,
        "inputs": {
            "complete": len(available),
            "different": sum(r["levels"][0] != r["levels"][-1] for r in available),
            "inconsistent": sum(not r["consistent"] for r in available),
            "veto_strict": results["R"]["n"] - results["V"]["n"],
            "veto_nominal": results["R"]["n"] - results["W"]["n"],
        },
        "audit": {
            "complete": len(audited),
            "inconsistent": sum(not r["endpoint"]["consistent"] for r in audited),
            "agreement": Counter(
                "same" if r["endpoint"]["sign"] == r["observed_sign"] else "different"
                for r in audited
            ),
            "robust": sum(r["endpoint"]["robust"] for r in audited),
        },
    }
