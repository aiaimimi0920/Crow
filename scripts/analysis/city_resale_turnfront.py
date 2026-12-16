"""Cross-city volume ordering with simultaneous precision intervals."""

from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations, product
from statistics import mean

from . import city_resale_turninterval as prior
from .city_fold_harness import project
from .run_city_resale_turnspan_source import TARGETS

ARMS = prior.ARMS
PAIRS = prior.PAIRS
extra_checks = prior.extra_checks


def ratios(now, old):
    def ratio(a, b, c, d):
        u, v = 2 * now[2] + a, 2 * old[2] + b
        x, y = 200 + 2 * now[3] + c, 200 + 2 * old[3] + d
        denominator = 200 * (u * y - v * x)
        if denominator <= 0 or u <= v:
            raise ValueError("nonpositive span")
        return Fraction((u - v) * x * y, denominator)

    values = [ratio(*offset) for offset in product((-1, 1), repeat=4)]
    return min(values), max(values), ratio(0, 0, 0, 0), now[1], now[3]


def compare(x, y, side):
    return [
        side * (int(x[0] > y[1]) - int(y[0] > x[1])),
        *(side * (int(a > b) - int(a < b)) for a, b in zip(x[2:], y[2:], strict=True)),
    ]


def ranks(series):
    by = {}
    if series:
        for k in TARGETS:
            _, v = prior.signal(series, k)
            if v:
                by[k] = ratios(series[0]["cities"][k], series[-1]["cities"][k])
    return by


def select(by, k, side):
    others = [compare(by[k], v, side) for j, v in by.items() if j != k]
    if len(others) < 3:
        return [False] * 4
    return [
        3 * votes.count(1) >= 2 * len(others) for votes in zip(*others, strict=True)
    ]


def replay(windows, clock, book, ids, train):
    _, (_, _, intervals) = book
    out = []
    for w in prior.replay(windows, clock, book, ids, train):
        t = w["origin"]
        by = ranks(intervals.get(t[:7], (None, None))[1])
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p = dict.fromkeys(ARMS, f["D"])
            p.update(N=f["N"], P=f["B"], A=f["H"])
            if p["A"] != f["D"]:
                flags = select(by, k, -c["forecast_sign"]["D"])
                for arm, keep in zip("BCHY", flags, strict=True):
                    if keep:
                        p[arm] = p["P"]
                if flags[0]:
                    p["R"] = p["A"]
            cells[k] = {**project(c, p), "ordering": by.get(k)}
        out.append({"origin": t, "cities": cells})
    return out


def pairs(rows, arm):
    months = defaultdict(list)
    for w in rows:
        eligible = []
        for c in w["cities"].values():
            p = c["forecast_sign"]
            if p[arm] != p["D"]:
                eligible.append((p[arm], c["observed_sign"], c["ordering"]))
        for (s, y, a), (other, z, b) in combinations(eligible, 2):
            if s == other and y * z == -1:
                months[w["origin"]].append(compare(a, b, y))
    result = {}
    for i, tag in enumerate(("bounds", "center", "week", "year")):
        values = [[q[i] for q in rows] for rows in months.values()]
        result[tag] = {
            "months": len(values),
            "pairs": dict(Counter(v for vs in values for v in vs)),
            "equal_month": (1 + mean(mean(v) for v in values)) / 2 if values else None,
        }
    return result


def audit(rows):
    return {**prior.audit(rows), "ordering": {arm: pairs(rows, arm) for arm in "PA"}}
