"""Breadth of support for the current direction, adjusted for concentration."""

from collections import Counter
from fractions import Fraction
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_yearmean import update


def effective(weights):
    total = sum(weights)
    squares = sum(x * x for x in weights)
    return [total * total, squares] if squares else [0, 1]


def profile(changes, h):
    positive = sorted(h * x for x in changes if h * x > 0)
    n = len(positive)
    median2 = positive[(n - 1) // 2] + positive[n // 2] if n else 0
    return {
        "cities": len(changes),
        "positive": n,
        "raw": effective(positive),
        "capped": effective([min(2 * x, median2) for x in positive]),
    }


def share(row, key):
    return Fraction(*row[key]) / row["cities"]


def decide(old, new):
    if not old["cities"] or old["cities"] != new["cities"]:
        raise ValueError("inconsistent peer counts")

    def low(p, key):
        a, b = p[key]
        return 2 * a < b * p["cities"]

    n = old["cities"]
    majority = 2 * new["positive"] > n
    crossed = not low(old, "raw") and low(new, "raw")
    clipped = not low(old, "capped") and low(new, "capped")
    checks = (
        majority and crossed,
        majority and low(new, "raw"),
        2 * old["positive"] >= n > 2 * new["positive"],
        crossed,
        majority and clipped,
    )
    return "".join(a for a, test in zip("PABCD", checks, strict=True) if test)


def quarters(cal, w, lag, mapping):
    m = history(cal, w, lag)[-1]
    dates = [add_months(m, j) for j in range(-5, 1)]
    if any(str(cal[z][0]) > w["issued_on"] for z in dates):
        raise ValueError("unpublished price in quarter")
    if not all(mapping.keys() <= cal[z][1].keys() for z in dates):
        return []
    return [
        {k: prod(cal[z][1][k] for z in period) - 1000**3 for k in mapping}
        for period in (dates[:3], dates[3:])
    ]


def replay(g, cal, lag, mapping):
    tape = []
    for i, w in enumerate(g["windows"]):
        panel = quarters(cal, w, lag, mapping) if i >= 19 else []
        support = {}
        cells = {}
        for k, c in w["cities"].items():
            h = c["forecast_sign"]["J"]
            eligible = c["quartile"] == 0 and (c["tick"] - 1000) * h <= 0
            if eligible != ("C" in c["flags"]):
                raise ValueError("different stall population")
            key = None
            actions = ""
            if eligible and panel:
                province = mapping[k]
                key = f"{province}:{h}"
                if key not in support:
                    support[key] = [
                        profile([v for j, v in p.items() if mapping[j] != province], h)
                        for p in panel
                    ]
                actions = decide(*support[key])
            cells[k] = {**update(c, actions), "support_key": key, "eligible": eligible}
        tape.append(
            {**w, "cities": cells, "support": support, "complete_panel": bool(panel)}
        )
    return tape


def ceiling(weights):
    best = current = 0
    for edge in sorted(weights):
        current += weights[edge]
        best = max(best, current)
    return best


def audit(seq, members, mapping):
    totals: Counter = Counter()
    provinces: Counter = Counter()
    buckets: dict[int, list[Counter]] = {h: [Counter(), Counter()] for h in (-1, 1)}
    ledger = []
    for w in seq:
        for k in members:
            c = w["cities"][k]
            if not c["eligible"]:
                continue
            totals["stalls"] += 1
            if c["support_key"] is None:
                totals["missing"] += 1
                continue
            old, new = w["support"][c["support_key"]]
            h, y = c["forecast_sign"]["J"], c["observed_sign"]
            gain = -h * y
            if 2 * new["positive"] > new["cities"]:
                x = share(new, "raw")
                buckets[h][0][x] += gain
                if x < share(old, "raw"):
                    buckets[h][1][x] += gain
            if "P" in c["flags"]:
                if "B" in c["flags"]:
                    raise ValueError("incompatible breadth conditions")
                provinces[mapping[k]] += gain
                totals[f"actual_{y}"] += gain
                ledger.append([w["origin"], k, h, gain])
    return {
        "net": provinces.total(),
        "drop_province": provinces.total() - max([0, *provinces.values()]),
        "counts": totals,
        "events": ledger,
        "upper": {
            str(h): [ceiling(t) for t in tables] for h, tables in buckets.items()
        },
    }
