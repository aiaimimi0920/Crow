"""One watch slot per region, plus a strictly post-outcome matched-month placebo."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from itertools import product

from . import city_resale_ridership as original

ARMS = original.ARMS
PAIRS = original.PAIRS
replay = original.replay
KEYS = ("watch", "within_random", "regions_random", "price", "random")


def allocation(scores, n):
    if not n:
        return dict.fromkeys(scores, Fraction())
    cut = sorted(scores.values(), reverse=True)[n - 1]
    remainder = n - sum(v > cut for v in scores.values())
    share = Fraction(remainder, sum(v == cut for v in scores.values()))
    return {k: share if v == cut else Fraction(int(v > cut)) for k, v in scores.items()}


def groups(w):
    areas = defaultdict(list)
    for k, c in w["cities"].items():
        if info := c.get("mobility"):
            _, q, score = info
            areas[q].append((score, c["forecast_pct"]["D"], c["observed_sign"] > 0, k))
    return dict(areas)


def grade(areas, other=None):
    if other is None:
        other = areas
    keys = sorted(areas.keys() & other.keys())
    if not keys:
        return {}
    budget = len(keys) // 4
    mobility = {}
    price = {}
    for q in keys:
        (score,) = {v[0] for v in other[q]}
        mobility[q] = score
        price[q] = max(v[1] for v in areas[q])
    ranks = allocation(mobility, budget)
    simple = allocation(price, budget)
    blind = Fraction(budget, len(keys))
    out = {}
    for q in keys:
        top = [v[2] for v in areas[q] if v[1] == price[q]]
        pick = Fraction(sum(top), len(top))
        random = Fraction(sum(v[2] for v in areas[q]), len(areas[q]))
        out[q] = (
            ranks[q] * pick,
            ranks[q] * random,
            blind * pick,
            simple[q] * pick,
            blind * random,
        )
    return out


def total(table):
    return [sum((v[i] for v in table.values()), Fraction()) for i in range(len(KEYS))]


def placebo(series):
    pairs = []
    for i, a in sorted(series.items()):
        if i + 12 not in series:
            continue
        b = series[i + 12]
        common = a.keys() & b.keys()
        if len(common) < 4:
            continue
        regular = swapped = Fraction()
        for own, other in ((a, b), (b, a)):
            kept = {q: own[q] for q in common}
            regular += total(grade(kept))[0]
            swapped += total(grade(kept, other))[0]
        pairs.append((i, len(common), regular, swapped))
    regular = sum((v[2] for v in pairs), Fraction())
    simulations = [sum(x) for x in product(*(v[2:] for v in pairs))]
    return {
        "pairs": [[i, n, str(x), str(y)] for i, n, x, y in pairs],
        "actual": str(regular),
        "swapped": str(sum((v[3] for v in pairs), Fraction())),
        "at_least": sum(z >= regular for z in simulations),
        "assignments": len(simulations),
    }


def summarize(series, first, last):
    by_area = defaultdict(Fraction)
    by_month = defaultdict(Fraction)
    sums = dict.fromkeys(KEYS, Fraction())
    monthly = []
    for i, a in sorted(series.items()):
        table = grade(a)
        for q, values in table.items():
            by_month[i] += values[0] - values[2]
            by_area[q] += values[0] - values[2]
        for k, v in zip(KEYS, total(table), strict=True):
            sums[k] += v
        monthly.append(
            {
                "month": str(date(i // 12, i % 12 + 1, 1))[:7],
                "places": len(a) // 4,
                "credits": {q: list(map(str, v)) for q, v in table.items() if any(v)},
            }
        )
    gap = sums["watch"] - sums["regions_random"]
    windows = {
        i: sum(by_month.get(j, Fraction()) for j in range(i, i + 6))
        for i in range(first, last - 4)
    }
    return {
        "totals": {k: str(v) for k, v in sums.items()},
        "monthly": monthly,
        "excess": {q: str(v) for q, v in by_area.items() if v},
        "without_region": str(gap - max(by_area.values(), default=Fraction())),
        "without_half": str(gap - max(windows.values(), default=Fraction())),
        "dates": placebo(series),
    }


def audit(rows):
    series = {}
    for w in rows:
        t = date.fromisoformat(w["origin"])
        if a := groups(w):
            series[t.year * 12 + t.month - 1] = a
    bounds = [date.fromisoformat(w["origin"]) for w in (rows[0], rows[-1])]
    first, last = (v.year * 12 + v.month - 1 for v in bounds)
    return {**original.audit(rows), "one_slot": summarize(series, first, last)}


def extra_checks(stats, transfer, checks):
    original.extra_checks(stats, transfer, checks)
    for name, panel in (("joint", stats["joint"]), ("other", transfer["market16"])):
        z = panel["all"]["audit"]["one_slot"]
        totals = z["totals"]
        dates = z["dates"]
        checks[name + "_one_slot"] = all(
            Fraction(totals["watch"]) > Fraction(totals[k])
            for k in ("regions_random", "price")
        )
        checks[name + "_concentration"] = (
            min(Fraction(z[k]) for k in ("without_half", "without_region")) > 0
        )
        checks[name + "_pair"] = Fraction(dates["actual"]) > Fraction(dates["swapped"])
    return {}
