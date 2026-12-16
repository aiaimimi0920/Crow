"""Local deceleration in the presence of a stronger new-home market."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from math import fsum, prod

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project

# T is the protocol's quarterly turn-down control; B is the frozen benchmark.
ARMS = "PDYSTFV"
PAIRS = tuple(a + "-L" for a in ARMS) + tuple("P-" + a for a in "BNJK") + ("L-N",)


def prices(series, city):
    return [v[city][0] for v in series] + [series[-4][city][1], series[-1][city][1]]


def quarter(xs, h):
    return prod(2 * x + h for x in xs)


def flags(r, n, h=1):
    ceiling = quarter(r[3:6], h)
    slow = ceiling < quarter(r[:3], -h)
    leading = quarter(n[3:6], -h) > max(ceiling, 2000**3)
    left = r[-2] - r[-1] > h
    right = n[-1] - n[-2] > h
    cross = left and right
    return (
        slow and leading and cross,
        slow and leading,
        cross,
        slow and left,
        slow and ceiling < 2000**3,
    )


def signal(r, n):
    if len(r) != 8 or len(n) != 8 or r[-1] <= 1000:
        raise ValueError("not a positive-year comparison")
    options = flags(r, n)
    return "".join(
        a
        for a, v in zip(ARMS, (*options, flags(r, n, 0)[0], options[0]), strict=True)
        if v
    )


def dated(pair, w):
    month = date.fromisoformat(w["reference_month"] + "-01")
    days = [add_months(month, j) for j in range(-5, 1)]
    if days[0] < min(pair[0]):
        return None
    if any(table[t]["public_by_day"] > w["issued_on"] for table in pair for t in days):
        raise ValueError("unreleased observations")
    return [[table[t]["ticks"] for t in days] for table in pair]


def replay(rows, pair):
    seq = []
    keys = sorted(next(iter(pair[0].values()))["ticks"])
    for w in rows:
        history = dated(pair, w)
        cells = {}
        if history:
            local, other = history
            new = {k: prices(other, k) for k in keys}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            b = f["L"]
            info = None
            active = ""
            if history and c["forecast_sign"]["L"] > 0 and local[-1][k][1] > 1000:
                r = prices(local, k)
                active = signal(r, new[k])
                offsets = []
                if "S" in active:
                    i = keys.index(k)
                    offsets = [
                        j
                        for j in range(len(keys))
                        if flags(r, new[keys[(i + j) % len(keys)]])[0]
                    ]
                if ("P" in active) != (0 in offsets):
                    raise ValueError("wrong pairing")
                info = {
                    "city": k,
                    "origin": w["origin"],
                    "flags": active,
                    "offsets": offsets,
                    "resale": r,
                    "new": new[k],
                    "baseline": b,
                    "truth": c["observed_sign"],
                    "pct": c["observed_pct"],
                }
            p = {a: f[a] for a in "LBNJK"}
            for a in ARMS:
                p[a] = b if a not in active else b / 2 if a == "V" else -b / 2
            cells[k] = {**project(c, p), "record": info}
        seq.append({**w, "cities": cells})
    return seq


def controls(tape, size, n):
    eligible = defaultdict(list)
    net = [0] * size
    errors: list[list[float]] = [[] for _ in range(size)]
    for r in tape:
        if "S" in r["flags"]:
            eligible[r["origin"]].append(r)
        b, y = r["baseline"], r["pct"]
        for j in r["offsets"]:
            net[j] -= r["truth"]
            errors[j].append(abs(-b / 2 - y) - abs(b - y))
    expected = Fraction()
    contested = 0
    for batch in eligible.values():
        count = sum("P" in r["flags"] for r in batch)
        contested += 0 < count < len(batch)
        expected -= Fraction(count, len(batch)) * sum(r["truth"] for r in batch)
    return {
        "blind": float(expected),
        "contested_months": contested,
        "net": net,
        "mae_delta_pp": [fsum(v) / n for v in errors],
    }
