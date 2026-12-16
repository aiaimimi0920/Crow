"""Challenge an error-driven crossing with observed sign votes from matured peers."""

from collections import defaultdict, deque
from datetime import date
from fractions import Fraction
from math import prod
from statistics import mean, median

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_chainbias import state
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathquota import folds
from .city_resale_pathrisk import ready
from .city_resale_votetwin import CLOCK


def settled(w, pool, states, cal, m, at):
    t = date.fromisoformat(w["origin"]).replace(day=1)
    dates = [add_months(t, j) for j in range(1, 7)]
    if dates[-1] >= m or max(cal[d][0] for d in dates) >= at:
        raise ValueError("unavailable training label")
    items = defaultdict(list)
    for k in sorted(pool):
        if key := states[k]:
            y = (prod(cal[d][1][k] for d in dates) - 10**18) / 10**16
            a = w["cities"][k]["forecast_pct"]["A"]
            items[key].append((abs(a), direction(y) == -key[0], y - a))
    out = {}
    for key, rows in items.items():
        sizes, votes, errors = zip(*rows, strict=True)
        out[key] = (median(sizes), Fraction(sum(votes), len(votes)), median(errors))
    return out


def rule(a, values, prior):
    if len(values) < 6:
        if prior:
            raise ValueError("lost training evidence")
        return None
    sizes, votes, errors = zip(*values, strict=True)
    shift = median(errors) / 2
    if not prior or len(values) != prior["n"] or shift != prior["local"]:
        raise ValueError("different bias")
    typical = median(sizes)
    rate = mean(votes)
    h = direction(a)
    d = direction(a + shift) == -h
    b = d and direction(h * typical + shift) == -h
    c = rate > Fraction(1, 2)
    return {
        "actions": "".join(
            a for a, flag in zip("PBCD", (c and d, b, c, d), strict=True) if flag
        ),
        "typical": typical,
        "vote": [rate.numerator, rate.denominator],
        "shift": shift,
        "months": len(values),
    }


def replay(g, cal, estimates, lag, corrections):
    seq = g["windows"]
    plans = folds(g["groups"])
    books = {j: deque(maxlen=36) for j in plans}
    cursor = next(i for i, w in enumerate(seq) if w["reference_month"] in estimates)
    pending = {}
    tape = []
    for i, w in enumerate(seq):
        at = date.fromisoformat(w["issued_on"])
        m = history(cal, w, lag)[-1]
        bounds = estimates.get(w["reference_month"], {})
        calls = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
        states = {k: state(a, bounds.get(k)) for k, a in calls.items()}
        if bounds:
            if max(cal[add_months(m, -j)][0] for j in range(24)) > at:
                raise ValueError("unavailable state")
            pending[i] = states
        while cursor < i and ready(seq[cursor], m, at, cal):
            previous = pending.pop(cursor)
            for name, (_, pool) in plans.items():
                books[name].append(settled(seq[cursor], pool, previous, cal, m, at))
            cursor += 1
        last, expected = corrections.get(w["origin"], [None, {}])
        rows = {}
        for name, (keys, _) in plans.items():
            book = books[name]
            if len(book) < 36:
                continue
            for k in keys:
                key = states[k]
                values = [v[key] for v in book if key in v]
                if r := rule(calls[k], values, expected.get(k)):
                    rows[k] = r
        if rows.keys() != expected.keys() or (
            rows and last != seq[cursor - 1]["origin"]
        ):
            raise ValueError("changed historical cohort")
        cells = {}
        for k, c in w["cities"].items():
            r = rows.get(k)
            cells[k] = apply(c, r if r and r["actions"] else None)
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows})
    return tape


def crossings(ledger):
    result = {}
    for h in (1, 0, -1):
        chosen = [r for r in ledger if "D" in r["actions"] and r["net"] == h]
        votes = [Fraction(*r["vote"]) for r in chosen]
        result[str(h)] = {
            "n": len(chosen),
            "typical": sum("B" in r["actions"] for r in chosen),
            "rate": float(mean(votes)) if votes else None,
        }
    return result
