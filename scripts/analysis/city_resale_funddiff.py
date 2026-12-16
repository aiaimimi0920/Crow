"""Check cumulative release differences under both prior-year vintages."""

from collections import Counter
from datetime import date
from fractions import Fraction
from itertools import product

from src.analysis.six_month.contracts import add_months

from . import city_resale_flowkernel as flow
from . import city_resale_pricequantile as prior
from .city_direction import direction
from .city_fold_harness import project

ARMS = flow.ARMS
PAIRS = flow.PAIRS


def bounds(x, growth):
    # Work in half units, including the 0.05 pp reporting uncertainty.
    if growth <= -1000 or x <= 0:
        raise ValueError("nonpositive cumulative factor or amount")
    corners = [
        (2 * x + a, Fraction(2000 * (2 * x + a), 2000 + 2 * growth + b))
        for a, b in product((-1, 1), repeat=2)
    ]
    values = [u - v for u, v in corners]
    base = [v for _, v in corners]
    return min(values), max(values), min(base), max(base)


def contrasts(values, rates):
    x, y, a, b = values
    g, h = rates
    now = bounds(x, g)
    last = bounds(y, h)
    if min(x - y, a - b) <= 1 or now[2] <= last[3]:
        return None
    diff = x - y - (a - b)
    return (
        int(diff > 2) - int(diff < -2),
        int(now[0] > last[1]) - int(last[0] > now[1]),
        direction(g),
        int(g > h + 1) - int(g < h - 1),
    )


def signal(index, info):
    m = date.fromisoformat(info["reference_month"] + "-01")
    if m.month < 3:
        return None
    rows = [index.get(str(add_months(m, lag))[:7]) for lag in (0, -1, -12, -13)]
    if any(not r or r[0] >= info["issued_on"] or not r[1] for r in rows):
        return None
    votes = [
        contrasts([r[1][i] for r in rows], [r[2][i] for r in rows[:2]])
        for i in range(2)
    ]
    if None in votes:
        return None
    return tuple(a if a == b else 0 for a, b in zip(*votes, strict=True))


def decide(f, old, votes):
    a = f["A"]
    p = dict.fromkeys(ARMS, a)
    p.update(N=f["N"], D=f["D"])
    if not votes or a * old >= 0:
        return p
    s = direction(old)
    raw, implied, level, change = [v == s for v in votes]
    both = raw and implied
    flags = {
        "B": both,
        "C": raw,
        "Y": implied,
        "P": level,
        "H": change,
        "R": both and not change,
    }
    value = s * min(abs(a), abs(old))
    p.update({arm: value for arm, yes in flags.items() if yes})
    return p


def replay(windows, clock, book, ids, train):
    data, (inputs, index) = book
    out = []
    prev = {}
    for w in prior.replay(windows, clock, (data, inputs), ids, train):
        t = w["origin"]
        votes = signal(index, clock[t])
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p = decide(f, prev.get(k, 0), votes)
            prev[k] = f["A"]
            cells[k] = {**project(c, p), "fund_votes": votes}
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    out = flow.audit(rows)
    states = Counter()
    months = {}
    for w in rows:
        first = next(iter(w["cities"].values()))
        if "fund_votes" not in first:
            continue
        votes = first["fund_votes"]
        if not votes:
            states["unavailable"] += 1
            continue
        a, b = votes[:2]
        if a and a == b:
            states["up" if a > 0 else "down"] += 1
        else:
            states["conflict" if a * b < 0 else "unresolved"] += 1
        months[w["origin"]] = votes
    gain = Counter()
    for t, _, net in out["actions"]["events"]:
        gain[t] += net
    out["funds"] = {
        "states": states,
        "months": months,
        "month_gain": gain,
        "without_best": sum(gain.values()) - max([0, *gain.values()]),
    }
    return out


def extra_checks(stats, transfer, checks):
    flow.extra_checks(stats, transfer, checks)
    for name, g in (("main", stats["joint"]), ("extra", transfer["market16"])):
        z = g["all"]
        checks[name + "_vs_change"] = checks.pop(name + "_static")
        checks[name + "_without_month"] = z["audit"]["funds"]["without_best"] > 0
    return {}
