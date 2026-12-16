"""Test changes in printed listing levels, independently of prior-year bases."""

from datetime import date
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from . import city_resale_rolloff as trend
from . import city_resale_twinyear as yearly
from .city_direction import direction
from .city_fold_harness import project

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS
GROUPS = {
    "all": set(),
    "outside_beijing": {"北京"},
    "outside_four": {"北京", "武汉", "温州", "宜昌"},
}


def bounds(x):
    v = Fraction(x)
    e = Fraction(1, 2 * 10 ** len(x.partition(".")[2]))
    return v - e, v + e


def compatible(old, new, rate):
    a, b = bounds(old)
    c, d = bounds(new)
    lo, hi = bounds(rate)
    return 100 * c <= b * (100 + hi) and 100 * d >= a * (100 + lo)


def changes(old, new):
    moves = []
    ratios = []
    for (x, _), (y, _), side in zip(old, new, (-1, 1, -1), strict=True):
        a, b = bounds(x)
        c, d = bounds(y)
        moves.append(side * (int(c > b) - int(d < a)))
        ratios.append(side * Fraction(y) / Fraction(x))
    return moves, ratios


def prepare(tables):
    out = {}
    conflicts = {}
    previous = None
    for t, values in sorted(tables.items()):
        now = date.fromisoformat(t)
        prior = tables.get(str(add_months(now, -12)))
        if prior:
            conflicts[t] = {
                k: [not compatible(x[0], *y) for x, y in zip(prior[k], v, strict=True)]
                for k, v in values.items()
            }
        if previous is not None and date.fromisoformat(previous) >= add_months(now, -3):
            batch = {}
            for k, v in values.items():
                moves, ratios = changes(tables[previous][k], v)
                earlier = out.get(previous, {}).get(k)
                batch[k] = (moves, ratios, earlier[0] if earlier else None, previous)
            out[t] = batch
        previous = t
    return out, conflicts


def decide(f, info):
    d = f["B"]
    p = dict.fromkeys(ARMS, d)
    p["N"] = f["N"]
    if info is not None:
        moves, _, earlier, _ = info
        target = -direction(d)
        stock, heat, days = [v == target and target != 0 for v in moves]
        both = stock and heat
        flags = {
            "B": both and days,
            "A": both,
            "C": both and earlier is not None and earlier[:2] == [target, target],
            "Y": stock and days,
            "P": stock,
            "H": heat,
            "R": days,
        }
        p.update({a: -d / 2 for a, flag in flags.items() if flag})
    return p


def replay(windows, clock, book, ids, train):
    data, (pair, series) = book
    out = []
    for w in trend.replay(windows, clock, (data, pair), ids, train):
        t = w["origin"]
        cells = {}
        for k, c in w["cities"].items():
            info = series.get(t, {}).get(k)
            cells[k] = {
                **project(c, decide(c["forecast_pct"], info)),
                "levels": info,
                "year_end": clock[t]["reference_month"],
            }
        out.append({"origin": t, "cities": cells})
    return out


def capture(scores, rises):
    n = len(scores) // 4
    if not n:
        return Fraction()
    cut = sorted(scores.values(), reverse=True)[n - 1]
    ahead = {k for k, v in scores.items() if v > cut}
    tied = {k for k, v in scores.items() if v == cut}
    return len(ahead & rises) + Fraction(
        (n - len(ahead)) * len(tied & rises), len(tied)
    )


def review(cs):
    down = {k: c for k, c in cs.items() if c["forecast_sign"]["D"] < 0}
    rises = {k for k, c in down.items() if c["observed_sign"] > 0}
    ratios = {k: c["levels"][1] for k, c in down.items()}
    ranks = {
        k: sum(
            int(x > y) + int(x >= y)
            for j, other in ratios.items()
            if j != k
            for x, y in zip(v, other, strict=True)
        )
        for k, v in ratios.items()
    }
    baseline = {k: c["forecast_pct"]["D"] for k, c in down.items()}
    out = {
        "from": next(iter(cs.values()))["levels"][3],
        "n": len(cs),
        "down": len(down),
        "rises": len(rises),
        "budget": len(down) // 4,
        "rank": str(capture(ranks, rises)),
        "baseline": str(capture(baseline, rises)),
    }
    for a in "AB":
        changed = [
            c for c in cs.values() if c["forecast_sign"][a] != c["forecast_sign"]["D"]
        ]
        out[a] = [
            sum(c["forecast_sign"][arm] == c["observed_sign"] for c in changed)
            for arm in (a, "D")
        ]
    return out


def audit(rows):
    results = {}
    for name, drop in GROUPS.items():
        monthly = {}
        for w in rows:
            cs = {
                k: c
                for k, c in w["cities"].items()
                if k not in drop and c.get("levels")
            }
            if cs:
                monthly[w["origin"]] = review(cs)
        results[name] = monthly
    return {**yearly.audit(rows), "review": results}


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, monthly in stats["joint"]["all"]["audit"]["review"].items():
        diff = [Fraction(v["rank"]) - Fraction(v["baseline"]) for v in monthly.values()]
        checks["capture_" + name] = sum(diff) > max([0, *diff])
    return {}
