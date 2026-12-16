"""Remove the local old forecast without changing a single monthly slot count."""

from fractions import Fraction
from math import fsum

from .city_resale_flatfill import bounds

RANKS = "HFQLXOU"


def tickets(values, n):
    if not 0 < n <= len(values):
        raise ValueError("invalid number of slots")
    cutoff = sorted(values.values(), reverse=True)[n - 1]
    left = n - sum(v > cutoff for v in values.values())
    tie = Fraction(left, sum(v == cutoff for v in values.values()))
    return {
        k: tie if v == cutoff else Fraction(int(v > cutoff)) for k, v in values.items()
    }


def ranks(old, l, ticks, s):
    cost = abs(Fraction(str(l)))
    benefit = abs(Fraction(str(old)))
    slow = -s * Fraction(bounds(ticks)[s + 1], 80_000_000)
    return {
        "H": benefit + 2 * slow - cost,
        "F": 2 * slow - cost,
        "Q": slow,
        "L": -cost,
        "X": -s * (ticks[-1] - 1000),
        "O": benefit,
        "U": 0,
    }


def allocation(features, selected):
    result = {
        a: tickets({k: v[a] for k, v in features.items()}, len(selected)) for a in RANKS
    }
    if (
        any(v != int(k in selected) for k, v in result["H"].items())
        or not selected <= features.keys()
    ):
        raise ValueError("half-pace selection mismatch")
    return result


def event(w, keys, ticks, s):
    rows = {
        k: w["cities"][k] for k in keys if w["cities"][k]["forecast_sign"]["L"] == s
    }
    selected = {k for k, c in rows.items() if c["forecast_sign"]["P"] == -s}
    if not selected:
        return None
    features = {
        k: ranks(c["old"], c["forecast_pct"]["L"], ticks[k], s)
        for k, c in rows.items()
        if c["same"]
    }
    weights = allocation(features, selected)
    gain = {k: -s * rows[k]["observed_sign"] for k in features}
    errors = {}
    for k in features:
        l = rows[k]["forecast_pct"]["L"]
        y = rows[k]["observed_pct"]
        errors[k] = abs(y + l / 2) - abs(y - l)
    return {
        "origin": w["origin"],
        "slots": len(selected),
        "eligible": len(features),
        "overlap": sum(weights["F"][k] for k in selected),
        "oracle": sum(sorted(gain.values(), reverse=True)[: len(selected)]),
        "net": {a: sum(v * gain[k] for k, v in p.items()) for a, p in weights.items()},
        "error": {
            a: fsum(float(v) * errors[k] for k, v in p.items())
            for a, p in weights.items()
        },
        "picks": {
            a: {k: str(v) for k, v in p.items() if v} for a, p in weights.items()
        },
    }
