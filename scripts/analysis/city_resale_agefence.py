"""Leave-one-out outlier tests of opposed half-year relative price changes."""

from collections import Counter
from fractions import Fraction
from math import inf
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_pmi_once import prices
from .city_resale_flatfill import history
from .city_resale_leaderage import ratios
from .city_resale_yearmean import update


def opposed(resale, new, sign):
    if sign == -1:
        resale = resale[6:] + resale[:6]
        new = new[6:] + new[:6]
    return ratios(resale, new, 1)[:2]


def margin(x, peers):
    if len(peers) < 8:
        raise ValueError("too few comparators")
    values = sorted(peers)
    half = len(values) // 2
    lower, upper = median(values[:half]), median(values[-half:])
    if x <= max(1, upper):
        return 0
    if upper == lower:
        return inf
    return (x - upper) / (upper - lower)


def decision(vals, others):
    if len(others) < 8:
        return "", None
    r, g = [margin(x, col) for x, col in zip(vals, zip(*others), strict=True)]
    score = min(r, g)
    tests = score > 1.5, r > 1.5, g > 1.5, score > 0, min(vals) > 1
    return "".join(a for a, ok in zip("PABCD", tests, strict=True) if ok), score


def replay(g, cal, pairs, lag):
    tape, ranks = [], []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        home = w["cities"]
        chosen = {}
        if i >= 19:
            for pair in pairs:
                if add_months(m, -11) < min(pair[0]):
                    continue
                keys = pair[0][m]["ticks"]
                for h in (-1, 1):
                    vals = {
                        k: opposed(
                            prices(pair[0], m, k, 12, w["issued_on"]),
                            prices(pair[1], m, k, 12, w["issued_on"]),
                            h,
                        )
                        for k in keys
                        if home[k]["forecast_sign"]["J"] == h
                    }
                    for k, x in vals.items():
                        chosen[k] = decision(x, [v for u, v in vals.items() if u != k])
        cells = {}
        rank = {}
        for k, c in home.items():
            flags, score = chosen.get(k, ("", None))
            if score is not None:
                rank[k] = score
            cells[k] = update(c, flags)
        ranks.append(rank)
        tape.append({**w, "cities": cells, "plans": {}})
    return tape, ranks


def ceiling(rows):
    bins: Counter = Counter()
    for _, c, score in rows:
        if score > 0:
            bins[score] -= c["forecast_sign"]["J"] * c["observed_sign"]
    current = best = 0
    for score in sorted(bins, reverse=True):
        current += bins[score]
        best = max(current, best)
    return best


def sample(rows, arm):
    totals: Counter = Counter()
    truth: Counter = Counter()
    draws: Counter = Counter()
    won = lost = 0
    for t, c, _ in rows:
        gain = -c["forecast_sign"]["J"] * c["observed_sign"]
        totals[t] += 1
        truth[t] += gain
        if arm in c["flags"]:
            draws[t] += 1
            won += gain > 0
            lost += gain < 0
    expected = sum(Fraction(n * truth[t], totals[t]) for t, n in draws.items())
    return {"saved": won, "lost": lost, "expected": float(expected)}


def audit(tape, ranks, members):
    rows = [
        (w["origin"], w["cities"][k], score)
        for w, rank in zip(tape, ranks, strict=True)
        for k, score in rank.items()
        if k in members
    ]
    sides = {}
    for h, name in [(1, "up"), (-1, "down")]:
        part = [r for r in rows if r[1]["forecast_sign"]["J"] == h]
        sides[name] = {
            "eligible": len(part),
            "ceiling": ceiling(part),
            **{a: sample(part, a) for a in "PABCD"},
        }
    events = [
        (
            w["origin"],
            k,
            c["forecast_sign"]["J"],
            c["observed_sign"],
            abs(c["forecast_pct"]["P"] - c["observed_pct"])
            - abs(c["forecast_pct"]["J"] - c["observed_pct"]),
        )
        for w in tape
        for k, c in w["cities"].items()
        if k in members and "P" in c["flags"]
    ]
    subsets = {}
    for name, skip in [("no_hk", {"海口"}), ("no_bs", {"北京", "深圳"})]:
        subsets[name] = {
            "net": sum(-h * y for _, k, h, y, _ in events if k not in skip),
            "error_change": sum(e for _, k, _, _, e in events if k not in skip),
        }
    return {
        **sides,
        "ceiling": ceiling(rows),
        "events": events,
        "subsets": subsets,
        "expected": sum(p["P"]["expected"] for p in sides.values()),
    }
