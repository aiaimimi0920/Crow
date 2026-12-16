"""One pressure step from paired predictions, never from next month's observations."""

from datetime import date
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_votetwin import CLOCK

ARMS = "PABCD"


def project(before, now, n):
    if not (before | now) <= set(range(n)):
        raise ValueError("unmatched ballots")
    keep = Fraction(len(before & now), len(before)) if before else Fraction(1)
    enter = (
        Fraction(len(now - before), n - len(before)) if len(before) < n else Fraction(0)
    )
    return keep * len(now) + enter * (n - len(now))


def decide(votes, city):
    rows = [row for k, row in votes.items() if k != city]
    n = len(rows)
    if 2 * sum(t > 0 for t, _, _ in rows) <= n:
        return "", None
    light, current, previous = (
        {i for i, v in enumerate(col) if v < 0} for col in zip(*rows, strict=True)
    )
    if len(current) <= len(light) or 2 * len(current) > n:
        return "", None
    model = project(light, current, n)
    time = project(previous, current, n)
    b, c = 2 * model > n, 2 * time > n
    choices = (b and c, True, b, c, len(current) > len(previous))
    return "".join(a for a, flag in zip(ARMS, choices, strict=True) if flag), {
        "n": n,
        "light": len(light),
        "current": len(current),
        "previous": len(previous),
        "model_step": str(model),
        "time_step": str(time),
    }


def clock(w, twin, mass, prev):
    if any(w[k] != row[k] for row in (twin, mass) for k in CLOCK):
        raise ValueError("different calendars")
    if prev and (
        str(add_months(date.fromisoformat(prev["origin"]), 1)) != w["origin"]
        or prev["issued_on"] >= w["issued_on"]
    ):
        raise ValueError("invalid previous release")


def replay(g, twin, mass, cal, lag):
    tape = []
    for i, (w, t, m) in enumerate(zip(g["windows"], twin, mass, strict=True)):
        history(cal, w, lag)
        clock(w, t, m, g["windows"][i - 1] if i else None)
        votes = {}
        if i >= 20:
            votes = {
                k: (
                    t["cities"][k]["forecast_sign"]["T"],
                    w["cities"][k]["forecast_sign"]["L"],
                    g["windows"][i - 1]["cities"][k]["forecast_sign"]["L"],
                )
                for k in g["groups"]["joint"]
            }
        cells = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NLJ"}
            base = m["cities"][k]
            if (
                any(f[a] != base["forecast_pct"][a] for a in "NLJ")
                or f["L"] != t["cities"][k]["forecast_pct"]["L"]
            ):
                raise ValueError("changed anchor")
            eligible = (
                votes and base["eligible"] and all(direction(v) > 0 for v in f.values())
            )
            flags, proof = decide(votes, k) if eligible else ("", None)
            f.update({a: -f["J"] / 2 if a in flags else f["J"] for a in ARMS})
            signs = {a: direction(v) for a, v in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("coverage changed")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "step": proof,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append({**{a: w[a] for a in CLOCK}, "cities": cells})
    return tape
