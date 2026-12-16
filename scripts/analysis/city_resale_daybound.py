"""Exact arrangement of the two non-working-day weights, including ties."""

from datetime import date
from fractions import Fraction as Q
from itertools import combinations, pairwise
from math import fsum

from .city_direction_metrics import hit
from .city_resale_workflow import DAY


def points(values):
    """One representative per open interval and every point face."""
    cuts = sorted({Q(0), Q(1), *(v for v in values if 0 <= v <= 1)})
    return cuts + [(a + b) / 2 for a, b in pairwise(cuts)]


def representatives(lines):
    # A boundary a + bx + cy = 0 is either vertical or y = u + vx.
    vertical = set()
    curves = {(Q(0), Q(0)), (Q(1), Q(0))}
    for a, b, c in lines:
        if c:
            curves.add((Q(-a, c), Q(-b, c)))
        elif b:
            vertical.add(Q(-a, b))
    for (u, v), (p, q) in combinations(curves, 2):
        if v != q:
            x = (p - u) / (v - q)
            if 0 <= u + v * x <= 1:
                vertical.add(x)
    for x in points(vertical):
        for y in points([u + v * x for u, v in curves]):
            yield x, y


def weights(p, days):
    start, end = date.fromisoformat(p["start"]), date.fromisoformat(p["end"])
    seq = [start + i * DAY for i in range((end - start).days + 1)]
    w = sum(days[d] for d in seq)
    weekend = sum(d.weekday() >= 5 and not days[d] for d in seq)
    if (w, len(seq)) != (p["days"]["W"], p["days"]["C"]):
        raise ValueError("different denominator")
    return w, weekend, len(seq) - w - weekend


def planes(periods, target, days):
    def constraint(left, right):
        # Require the lowest possible right rate > highest possible left.
        low, high = right["low"], left["high"]
        return tuple(
            low * x - high * y
            for x, y in zip(weights(left, days), weights(right, days), strict=True)
        )

    a, b, c = periods if target == 1 else periods[::-1]
    return constraint(a, b), constraint(b, c)


def action_set(rules, x, y):
    # Common denominators eliminate rounding at intersections and open edges.
    q = x.denominator * y.denominator
    i, j = x.numerator * y.denominator, y.numerator * x.denominator
    return frozenset(
        t
        for t, pair in rules.items()
        if all(a * q + b * i + c * j > 0 for a, b, c in pair)
    )


def patterns(rules):
    # Constant-sign lines need no subdivision. Keep equality on any edge.
    lines = set()
    for pair in rules.values():
        for a, b, c in pair:
            if a + min(0, b) + min(0, c) <= 0 < a + max(0, b) + max(0, c):
                lines.add((a, b, c))
    return {action_set(rules, x, y) for x, y in representatives(lines)}


def metrics(c):
    l = c["forecast_pct"]["L"]
    truth = c["observed_pct"]
    gain = int(-c["forecast_sign"]["L"] == c["observed_sign"]) - int(hit(c, "L"))
    return gain, abs(-l / 2 - truth) - abs(l - truth)


def describe(sets, rows):
    forced = frozenset.intersection(*sets)
    possible = frozenset.union(*sets)
    costs = {t: metrics(rows[t]) for t in possible}
    outcomes = [
        (sum(costs[t][0] for t in q), fsum(costs[t][1] for t in sorted(q)))
        for q in sets
    ]
    high = max(v for v, _ in outcomes)
    return {
        "patterns": len(sets),
        "min_net": min(v for v, _ in outcomes),
        "max_net": high,
        "best_sum_error_delta_pp": min(cost for v, cost in outcomes if v == high),
        "forced_losses": sorted(t for t in forced if costs[t][0] < 0),
        "possible_gains": sorted(t for t in possible if costs[t][0] > 0),
        "possible_changes": len(possible),
        "forced_changes": len(forced),
    }


def evaluate(seq, city, days):
    rows = {
        w["origin"]: w["cities"][city]
        for w in seq
        if "current" in w["cities"].get(city, {})
    }
    raw = {}
    confirmed = {}
    for t, c in rows.items():
        goal = -c["forecast_sign"]["L"]
        if not goal or c["current"]["status"] != "ok":
            continue
        raw[t] = planes(c["current"]["periods"], goal, days)
        if goal * c["delta"] > 1:
            confirmed[t] = raw[t]
    for arm, rules, point in (("W", confirmed, 0), ("C", confirmed, 1), ("V", raw, 0)):
        actual = {
            t
            for t, c in rows.items()
            if c["forecast_sign"][arm] != c["forecast_sign"]["L"]
        }
        if action_set(rules, Q(point), Q(point)) != actual:
            raise ValueError("different endpoint actions")
    return {
        tag: describe(patterns(rules), rows)
        for tag, rules in (("confirmed", confirmed), ("volume", raw))
    }


def ceiling(cities, members, base):
    result = {}
    for mode in ("confirmed", "volume"):
        items = [v[mode] for k, v in cities.items() if k in members]
        gained = sum(q["max_net"] for q in items)
        lost = sum(q["min_net"] for q in items)
        delta = fsum(q["best_sum_error_delta_pp"] for q in items)
        result[mode] = {
            "min_net": lost,
            "max_net": gained,
            "panels": {
                tag: {
                    "n": base[tag]["n"],
                    "max_hits": base[tag]["scores"]["L"]["hits"] + gained,
                    "best_mae_at_max": base[tag]["scores"]["L"]["mae_pp"]
                    + delta / base[tag]["n"],
                    "directional_n": base[tag]["scores"]["L"]["directional_n"],
                }
                for tag in ("all", "recent")
            },
        }
    return result
