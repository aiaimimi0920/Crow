"""Measure whether a directionally aligned forecast has already discounted old speed."""

from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_fanbrake import inputs
from .city_resale_paceband import adjust


def slower(x, h):
    before = prod(2000 + 2 * y - h for y in x[:3])
    now = prod(2000 + 2 * y + h for y in x[3:])
    return (now - before) * h < 0


def proposal(f, prior, x, reference):
    h = direction(f)
    shrink = abs(reference["P"]) > abs(f)
    b = f - (reference["C"] - f)
    c = f - (reference["B"] - f)
    strong = shrink and prior is not None and h * (prior - f) > 0 and slower(x, h)
    p = b if strong else f
    return {
        "P": p,
        "B": b,
        "C": c,
        "D": -f / 2 if strong and abs(prior) > 2 * abs(f) else p,
    }


def replay(g, cal, stage, old):
    moves = {}
    calls = {}
    for w in g["windows"]:
        t = w["origin"]
        early = str(add_months(date.fromisoformat(t), -3))
        ticks = inputs(cal, w, {"initial": 2, "revision": 1}[stage])
        calls[t] = {k: r["forecast_pct"]["A"] for k, r in w["cities"].items()}
        prior = calls.get(early, {})
        saved = old.get(t, {}).copy()
        for k, x in ticks.items():
            f = calls[t][k]
            ref = adjust(x, f) if direction(f) else None
            if ref != saved.pop(k, None):
                raise ValueError("unmatched prior envelope")
            if ref:
                moves.setdefault(t, {})[k] = proposal(f, prior.get(k), x, ref)
        if saved:
            raise ValueError("missing prior price")
    return moves
