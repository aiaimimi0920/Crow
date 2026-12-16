"""Separate coverage of Beijing seller/buyer evidence from any price forecast."""

from . import city_resale_bargain as bargain
from . import city_resale_buyerflow as flow
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def agree(votes):
    known = [v for v in votes if v]
    return known[0] if len(known) >= 2 and len(set(known)) == 1 else 0


def book(windows):
    concessions = bargain.records()
    entrants = flow.records()
    signals = {}
    for w in windows:
        t = w["origin"]
        info = w["cities"]["北京"]["evidence"]
        sides = [
            bargain.votes(concessions.get(t, []), t)["D"],
            info["both"]["q"],
            flow.votes(entrants.get(t, []), t)["S"],
        ]
        if any(sides):
            signals[t] = [agree(sides), *sides]
    return signals


def replay(g, signals):
    tape = []
    for w in g["windows"]:
        t = w["origin"]
        if w["issued_on"] < t:
            raise ValueError("early issue")
        rows = {}
        if t in signals:
            h = w["cities"]["北京"]["forecast_sign"]["A"]
            rows["北京"] = {
                "actions": "".join(
                    a for a, s in zip("PBCD", signals[t], strict=True) if h * s < 0
                )
            }
        tape.append(
            {
                **{k: w[k] for k in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape
