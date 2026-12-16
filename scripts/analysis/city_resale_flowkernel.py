"""Project the latest cross-city price transitions, excluding the target city."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from math import lcm

from . import city_resale_pricequantile as prior
from . import city_resale_spellnews as check
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices

ARMS = prior.ARMS
PAIRS = prior.PAIRS
SIDES = (-1, 0, 1)


def project_votes(counts, start, gap):
    """Use one common denominator per step so exact ties stay ties."""
    if gap not in (1, 2):
        raise ValueError("unexpected price gap")
    weights = {s: [2 * counts[s, j] + 1 for j in SIDES] for s in SIDES}
    unit = lcm(*(sum(row) for row in weights.values()))
    matrix = {s: [v * (unit // sum(row)) for v in row] for s, row in weights.items()}
    states = {(start, 0): 1}
    for i in range(gap + 6):
        nxt = defaultdict(int)
        for (s, votes), mass in states.items():
            for j, rate in zip(SIDES, matrix[s], strict=True):
                nxt[j, votes + (j if i >= gap else 0)] += mass * rate
        states = nxt
    total = unit ** (gap + 6)
    return {
        sign: Fraction(sum(v for (_, q), v in states.items() if sign * q > 0), total)
        for sign in (-1, 1)
    }


def supports(cal, info, cities):
    m = date.fromisoformat(info["reference_month"] + "-01")
    t = date.fromisoformat(info["origin"])
    gap = (t.year - m.year) * 12 + t.month - m.month
    steps = {
        k: tuple(direction(x - 1000) for x in prices(cal, m, k, 2, info["issued_on"]))
        for k in cities
    }
    if len(steps) < 2:
        raise ValueError("no other cities")
    counts = Counter(steps.values())
    signals = {}
    for pair in counts:
        others = counts.copy()
        others[pair] -= 1
        static = {
            s: Fraction(sum(others[j, s] for j in SIDES), len(steps) - 1)
            for s in (-1, 1)
        }
        signals[pair] = project_votes(others, pair[1], gap), static
    return {k: signals[v] for k, v in steps.items()}


def decide(f, used, new):
    a = f["A"]
    s = direction(a)
    out = dict.fromkeys(ARMS, a)
    out.update(N=f["N"], D=f["D"])
    if not s:
        return out
    u, n = used[0][-s], new[0][-s]
    both = min(u, n) * 3 >= 2
    static = min(used[1][-s], new[1][-s]) * 3 >= 2
    rules = {
        "B": both,
        "C": u * 3 >= 2,
        "Y": n * 3 >= 2,
        "P": min(u, n) * 2 > 1,
        "H": static,
        "R": both and not static,
    }
    out.update({arm: -a / 2 for arm, yes in rules.items() if yes})
    return out


def replay(windows, clock, book, ids, train):
    out = []
    for w in prior.replay(windows, clock, book, ids, train):
        t = w["origin"]
        cs = w["cities"]
        used, new = [supports(cal, clock[t], cs) for cal in book[1][0][0]]
        cells = {
            k: project(c, decide(c["forecast_pct"], used[k], new[k]))
            for k, c in cs.items()
        }
        out.append({"origin": t, "cities": cells})
    return out


def split_errors(cities, arm):
    errors = Counter()
    for c in cities:
        s = c["forecast_sign"][arm]
        y = c["observed_sign"]
        if not s or not y:
            errors["flat_cases"] += 1
            errors["flat_wrong"] += s != y
        elif s != y:
            errors["miss_up" if y > 0 else "miss_down"] += 1
    u, d = errors["miss_up"], errors["miss_down"]
    errors.update(months=1, count_floor=abs(u - d), allocation=2 * min(u, d))
    return errors


def audit(rows):
    out = prior.audit(rows)
    groups = defaultdict(lambda: {arm: Counter() for arm in "AB"})
    prev = 0
    for i, w in enumerate(rows):
        if "prior" not in next(iter(w["cities"].values())):
            continue
        cs = w["cities"].values()
        now = sum(c["forecast_sign"]["A"] for c in cs)
        tags = ["common"]
        if i >= len(rows) - 32:
            tags.append("last32")
        if now * prev < 0:
            tags.append("reversal")
        prev = now
        for arm in "AB":
            losses = split_errors(cs, arm)
            for tag in tags:
                groups[tag][arm].update(losses)
    out["errors"] = dict(groups)
    return out


def extra_checks(stats, transfer, checks):
    check.extra_checks(stats, transfer, checks)
    for name, g in (("main", stats["joint"]), ("extra", transfer["market16"])):
        z = g["all"]
        errs = z["audit"]["errors"]["common"]
        checks[name + "_count"] = errs["B"]["count_floor"] < errs["A"]["count_floor"]
        checks[name + "_remaining"] = z["audit"]["changes"]["remaining"]["net"] > 0
        checks[name + "_static"] = z["pairs"]["B-H"]["net"] > 0
    return {}
