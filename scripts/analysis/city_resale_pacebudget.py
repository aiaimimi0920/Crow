"""Within signed forecast groups, redistribute a fixed sum with no fitted labels."""

from collections import defaultdict
from fractions import Fraction
from math import fsum
from statistics import mean

from .city_direction import direction
from .city_resale_flatfill import history

ARMS = "PXYRAFHE"


def distribute(calls, ticks):
    """One same-sign bucket. x and y are expressed in twentieths of a point."""
    if len(set(map(direction, calls.values()))) != 1 or not direction(
        next(iter(calls.values()))
    ):
        raise ValueError("expected a signed bucket")
    n = len(calls)
    center = mean(calls.values())
    x = {k: 2 * (ticks[k][2] - 1000) for k in calls}
    y = {k: ticks[k][0] + ticks[k][1] - 2000 for k in calls}
    sx, sy = sum(x.values()), sum(y.values())
    out = {}
    for k, l in calls.items():
        u, v = n * x[k] - sx, sy - n * y[k]
        d = 20 * n
        direct = l + (x[k] - y[k]) / 20
        out[k] = (
            {
                "P": l + (u + v) / d,
                "X": l + u / d,
                "Y": l + v / d,
                "R": l - (u + v) / d,
                "A": direct if direction(direct) else l,
                "H": (l + center) / 2,
                "E": center,
            },
            [u + v, d],
        )
    for arm in "PXYRHE":
        if any(not direction(f[arm]) for f, _ in out.values()):
            for k, (f, _) in out.items():
                f[arm] = calls[k]
        if abs(fsum(f[arm] for f, _ in out.values()) - fsum(calls.values())) > 1e-10:
            raise ValueError("bucket total changed")
    for k, (f, _) in out.items():
        l = calls[k]
        f["F"] = -l / 2 if l * f["P"] < 0 else l
    return out


def replay(g, cal, lag):
    tape = []
    for i, w in enumerate(g["windows"]):
        months = history(cal, w, lag)
        calls = {k: c["forecast_pct"]["L"] for k, c in w["cities"].items()}
        assigned = {}
        if i >= 19:
            for tag in ("joint", "market16"):
                for sign in (-1, 1):
                    pool = {
                        k: calls[k]
                        for k in g["groups"][tag]
                        if direction(calls[k]) == sign
                    }
                    if pool:
                        ticks = {k: [cal[m][1][k] for m in months] for k in pool}
                        assigned.update(distribute(pool, ticks))
            if set(assigned) != {k for k, l in calls.items() if direction(l)}:
                raise ValueError("missing market members")
        cells = {}
        for k, r in w["cities"].items():
            l = calls[k]
            choices, slope = assigned.get(k, (dict.fromkeys(ARMS, l), [0, 1]))
            f = {"N": r["forecast_pct"]["N"], "L": l, **choices}
            signs = {a: direction(v) for a, v in f.items()}
            if (
                len(set(map(bool, signs.values()))) != 1
                or not signs["L"] == signs["H"] == signs["E"]
            ):
                raise ValueError("unexpected sign or coverage")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "slope": slope,
                "observed_sign": r["observed_sign"],
                "observed_pct": r["observed_pct"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "cities": cells,
            }
        )
    return tape


def crossings(seq):
    """Ex post only. Key by the exact decimal forecast divided by adverse slope."""
    jumps: dict[Fraction, list[int]] = defaultdict(lambda: [0, 0])
    for i, w in enumerate(seq):
        for c in w["cities"].values():
            sign = c["forecast_sign"]["L"]
            num, den = c["slope"]
            if sign * num >= 0:
                continue
            key = -Fraction(str(c["forecast_pct"]["L"])) * den / num
            change = -sign * c["observed_sign"]
            jumps[key][0] += change
            if i >= len(seq) - 70:
                jumps[key][1] += change
    return jumps


def frontier(tables):
    """One positive multiplier shared across all supplied calendars."""
    if not tables:
        raise ValueError("empty comparison")
    by_point = defaultdict(list)
    for k, jumps in tables.items():
        for p, (x, y) in jumps.items():
            by_point[p].append((k, x, y))
    totals = {k: [0, 0] for k in tables}
    count = 0
    best_full = best_recent = 0
    first = None
    points = sorted(by_point)
    for i, p in enumerate(points):
        for k, x, y in by_point[p]:
            totals[k][0] += x
            totals[k][1] += y
        full = min(v[0] for v in totals.values())
        recent = min(v[1] for v in totals.values())
        best_full = max(best_full, full)
        best_recent = max(best_recent, recent)
        if full > 0 and recent >= 0:
            count += 1
            if first is None:
                first = [str(p), str(points[i + 1]) if i + 1 < len(points) else None]
    return {
        "intervals": len(points) + 1,
        "best_min_full": best_full,
        "best_min_recent": best_recent,
        "feasible": count,
        "first_open": first,
    }
