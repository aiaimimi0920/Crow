"""Sharp sign-gain bounds with a single latent rate for each city and month."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from itertools import product
from math import fsum, prod

from src.analysis.six_month.contracts import add_months

from .city_direction_metrics import error
from .city_pmi_once import prices


def feasible(ticks, targets):
    """Price levels satisfy X[j] <= factor * X[i]; strict wins equal ties."""
    n = len(ticks) + 1
    bound = [[None] * n for _ in range(n)]

    def edge(i, j, q, strict):
        b = (q, not strict)
        if bound[i][j] is None or b < bound[i][j]:
            bound[i][j] = b

    for i, v in enumerate(ticks):
        edge(i, i + 1, Fraction(2 * v + 1, 2000), False)
        edge(i + 1, i, Fraction(2000, 2 * v - 1), False)
    for i, sign in targets:
        if sign >= 0:
            edge(i + 6, i, Fraction(1), sign > 0)
        if sign <= 0:
            edge(i, i + 6, Fraction(1), sign < 0)
    for k in range(n):
        for i in range(n):
            left = bound[i][k]
            if left is None:
                continue
            for j, right in enumerate(bound[k]):
                if right is not None:
                    edge(i, j, left[0] * right[0], not (left[1] and right[1]))
            if bound[i][i] is not None and bound[i][i] < (1, True):
                return False
    return True


def options(ticks):
    lo = prod(2 * x - 1 for x in ticks)
    hi = prod(2 * x + 1 for x in ticks)
    unit = 2000**6
    return [s for s, q in ((-1, lo < unit), (0, lo <= unit <= hi), (1, hi > unit)) if q]


def jointly(rows):
    start = rows[0]["i"]
    months = {}
    choices = []
    for r in rows:
        i = r["i"] - start
        for j, v in enumerate(r["ticks"], i):
            if months.setdefault(j, v) != v:
                raise ValueError("conflicting monthly rates")
        choices.append([(i, y, y * r["s"]) for y in r["options"]])
    ticks = [months[j] for j in range(len(months))]
    outer = [sum(f(v[2] for v in group) for group in choices) for f in (min, max)]

    def extreme(orientation):
        # Try the unconstrained optimum first. Only branch if intervals conflict.
        best = None
        order = [sorted(v, key=lambda x: orientation * x[2]) for v in choices]
        for pick in product(*order):
            score = sum(z for _, _, z in pick)
            if best is not None and orientation * (score - best) >= 0:
                continue
            if feasible(ticks, [(i, y) for i, y, _ in pick]):
                best = score
                if best == outer[int(orientation < 0)]:
                    break
        if best is None:
            raise ValueError("no attainable sign pattern")
        return best

    return {
        "start": start,
        "n": len(rows),
        "outer": outer,
        "bound": [extreme(1), extreme(-1)],
    }


def components(events):
    by = defaultdict(list)
    for r in events:
        if len(r["options"]) > 1:
            by[r["city"]].append(r)
    result = []
    for k, rows in by.items():
        group = []
        for r in sorted(rows, key=lambda x: x["i"]):
            if group and r["i"] - group[-1]["i"] >= 6:
                result.append({"city": k, **jointly(group)})
                group = []
            group.append(r)
        result.append({"city": k, **jointly(group)})
    return result


def events(rows, cal, arm):
    result = []
    for i, w in enumerate(rows):
        t = date.fromisoformat(w["origin"]).replace(day=1)
        for k, c in w["cities"].items():
            f = c["forecast_sign"]
            if f[arm] == f["N"]:
                continue
            if f[arm] * f["N"] != -1:
                raise ValueError("different coverage")
            ticks = prices(cal, add_months(t, 6), k, 6)
            num = prod(ticks) - 10**18
            y = (num > 0) - (num < 0)
            if y != c["observed_sign"] or abs(num / 10**16 - c["observed_pct"]) > 1e-10:
                raise ValueError("different baseline outcome")
            result.append(
                {
                    "i": i,
                    "city": k,
                    "s": f[arm],
                    "y": y,
                    "ticks": ticks,
                    "options": options(ticks),
                    "error": error(c, arm) - error(c, "N"),
                    "band": int(abs(num) >= 5 * 10**15) + int(abs(num) >= 10**16),
                }
            )
    return result


def summary(changes):
    def effect(rs):
        return {
            "n": len(rs),
            "net": sum(r["s"] * r["y"] for r in rs),
            "sum_error": fsum(r["error"] for r in rs),
            "side": {
                str(v): sum(r["s"] * v for r in rs if r["y"] == v) for v in (-1, 1)
            },
        }

    parts = components(changes)
    stable = effect([r for r in changes if len(r["options"]) == 1])
    bands = [effect([r for r in changes if r["band"] == v]) for v in range(3)]

    def bounds(name):
        return [stable["net"] + sum(x[name][i] for x in parts) for i in range(2)]

    sharp = bounds("bound")
    return {
        "all": effect(changes),
        "stable": stable,
        "bands": bands,
        "components": parts,
        "outer": bounds("outer"),
        "bound": sharp,
        "strong": sharp[0] > 0 and bands[2]["net"] > 0,
    }
