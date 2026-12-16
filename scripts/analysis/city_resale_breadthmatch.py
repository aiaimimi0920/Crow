"""Do cities participate in months when the rest of the country moves together?"""

from collections import Counter
from fractions import Fraction
from math import prod
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_yearmean import update


def sign(x):
    return int(x > 0) - int(x < 0)


def nearest(past, current):
    distances = [abs(x - current) for x in past]
    cutoff = sorted(distances)[11]
    return [i for i, d in enumerate(distances) if d <= cutoff]


def mismatch(values, h):
    net = -h * sum(sign(x - 1000) for x in values)
    size = len(values)
    reverse = h * (prod(2 * x + h for x in values) - 2000**size) < 0
    return net, size, reverse


def signal(values, past, current, latest, h):
    def stats(target):
        return mismatch([values[i] for i in nearest(past, target)], h)

    n, size, against = stats(current)
    raw, _, broad = mismatch(values, h)
    count, _, published = stats(latest)
    majority = h * current > 0
    yes = (
        majority and n > 0 and against,
        majority and n > 0,
        majority and against,
        majority and raw > 0 and broad,
        h * latest > 0 and count > 0 and published,
    )
    return {
        "flags": "".join(a for a, v in zip("PABCD", yes, strict=True) if v),
        "majority": majority,
        "near": n,
        "months": size,
        "full": raw,
    }


def predict(panel, calls, mapping):
    def external(row):
        by: Counter = Counter()
        for k, v in row.items():
            by[mapping[k]] += v
        total = by.total()
        return {p: total - v for p, v in by.items()}

    breadth = [
        external({k: sign(v - 1000) for k, v in month.items() if k in mapping})
        for month in panel
    ]
    current = external(calls)
    return {
        k: signal(
            [r[k] for r in panel[:-1]],
            [r[mapping[k]] for r in breadth[:-1]],
            current[mapping[k]],
            breadth[-1][mapping[k]],
            h,
        )
        for k, h in calls.items()
        if h
    }


def replay(g, cal, lag, mapping):
    tape = []
    for w in g["windows"]:
        cs = w["cities"]
        m = history(cal, w, lag)[-1]
        months = [add_months(m, i) for i in range(-36, 1)]
        signals = {}
        if cs.keys() == mapping.keys() and months[0] >= min(cal):
            if any(str(cal[q][0]) > w["issued_on"] for q in months):
                raise ValueError("future market breadth")
            panel = [cal[q][1] for q in months]
            if all(mapping.keys() <= row.keys() for row in panel):
                signals = predict(
                    panel, {k: c["forecast_sign"]["J"] for k, c in cs.items()}, mapping
                )
        cells = {
            k: update(c, signals.get(k, {}).get("flags", "")) for k, c in cs.items()
        }
        tape.append({**w, "cities": cells, "breadth": signals})
    return tape


def ranking(seq, members):
    totals: Counter = Counter()
    monthly = []
    for w in seq:
        count: Counter = Counter()
        for h in (-1, 1):
            rows = []
            for k in members:
                c = w["cities"][k]
                r = w["breadth"].get(k)
                if (
                    not r
                    or not r["majority"]
                    or c["forecast_sign"]["J"] != h
                    or not c["observed_sign"]
                ):
                    continue
                scores = (
                    Fraction(r["near"], r["months"]),
                    r["full"],
                    -abs(c["forecast_pct"]["J"]),
                )
                rows.append((c["observed_sign"] != h, scores))
            right = [r for miss, r in rows if not miss]
            for miss, x in rows:
                if miss:
                    count["n"] += len(right)
                    for y in right:
                        for a, u, v in zip(("near", "full", "size"), x, y, strict=True):
                            count[a] += 1 + sign(u - v)
        if count["n"]:
            monthly.append(count)
            totals.update(count)
    out: dict = {"pairs": totals["n"], "origins": len(monthly)}
    if monthly:
        for key in ("near", "full", "size"):
            out[key] = [
                totals[key] / (2 * totals["n"]),
                mean(row[key] / (2 * row["n"]) for row in monthly),
            ]
    return out


def audit(seq, members, mapping):
    by_region: Counter = Counter()
    events = []
    for w in seq:
        for k in members:
            c = w["cities"][k]
            if "P" in c["flags"]:
                h = c["forecast_sign"]["J"]
                gain = -h * c["observed_sign"]
                by_region[mapping[k]] += gain
                events.append([w["origin"], k, h, gain])
    net = by_region.total()
    return {
        "net": net,
        "no_hubei": net - by_region["湖北"],
        "drop_province": net - max([0, *by_region.values()]),
        "events": events,
        "by_direction": {
            str(h): dict(Counter(e[-1] for e in events if e[2] == h)) for h in (-1, 1)
        },
        "rank": ranking(seq, members),
        "recent_rank": ranking(seq[-70:], members),
    }
