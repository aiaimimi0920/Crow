"""Compare old calls with their known first half, never with their final targets."""

from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import bounds, history

ARMS = "PABCDX"


def gaps(old, ticks):
    s = direction(old)
    band = bounds(ticks)
    return tuple(
        abs(Fraction(str(old))) - s * Fraction(band[i], 40_000_000) for i in (1 + s, 1)
    )


def decisions(calls, previous, ticks):
    sides = {k: direction(v) for k, v in previous.items()}
    deficits = {k: gaps(v, ticks[k]) for k, v in previous.items()}
    output = {}
    for k, l in calls.items():
        s = sides[k]
        cohort = [j for j in sides if j != k and sides[j] == s and s]
        breadth = [sum(deficits[j][i] > 0 for j in cohort) for i in (0, 1)]
        votes = [
            2 * len(cohort) >= len(sides) - 1 and 2 * b > len(cohort) for b in breadth
        ]
        same = bool(s and s == direction(l))
        gap, center = deficits[k]
        needed = abs(Fraction(str(l)))
        on = {
            "P": votes[0] and gap > needed,
            "A": gap > needed,
            "B": votes[0],
            "C": votes[0] and gap > 0,
            "D": votes[1] and center > needed,
            "X": votes[0] and s * (ticks[k][-1] - 1000) < 0,
        }
        output[k] = {
            "same": same,
            "old": previous[k],
            "gap_pp": float(gap),
            "peers": len(cohort),
            "behind": breadth,
            "calls": {a: -l / 2 if same and flag else l for a, flag in on.items()},
        }
    return output


def replay(seq, groups, cal, lag):
    tape = []
    past: dict[str, dict] = {}
    for i, w in enumerate(seq):
        dates = history(cal, w, lag)
        e = str(add_months(dates[-1], -3))[:7]
        calls = {k: c["forecast_pct"]["L"] for k, c in w["cities"].items()}
        evidence = {}
        if i >= 19:
            if len(past) >= lag + 3 and e not in past:
                raise ValueError("missing half-way origin")
            if e in past:
                for pool in ("joint", "market16"):
                    keys = groups[pool]
                    evidence.update(
                        decisions(
                            {k: calls[k] for k in keys},
                            {k: past[e][k] for k in keys},
                            {k: [cal[d][1][k] for d in dates] for k in keys},
                        )
                    )
            past[w["origin"][:7]] = calls
        cities = {}
        for k, l in calls.items():
            c = w["cities"][k]
            meta = evidence.get(k, {"same": False})
            fs = {
                "N": c["forecast_pct"]["N"],
                "L": l,
                **meta.pop("calls", dict.fromkeys(ARMS, l)),
            }
            cities[k] = {
                **meta,
                "forecast_pct": fs,
                "forecast_sign": {a: direction(v) for a, v in fs.items()},
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "old_origin_month": e if evidence else None,
                "cities": cities,
            }
        )
    return tape
