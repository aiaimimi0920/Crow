"""Aggregate four successive observed weeks and implied prior-year bases."""

from collections import Counter
from datetime import date, timedelta
from fractions import Fraction
from itertools import combinations, product

from . import city_resale_turnfront as front
from . import city_resale_turninterval as prior
from . import city_resale_turnspan as fixed
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .run_city_resale_turnspan_source import TARGETS

ARMS = prior.ARMS
PAIRS = prior.PAIRS
extra_checks = prior.extra_checks


def total(facts):
    if len(facts) != 4 or any(a <= 0 or v <= -100 for a, v, _, _ in facts):
        raise ValueError("invalid weekly basis")

    def ratio(positions, offset):
        areas = [2 * r[0] + s for r, s in zip(facts, positions, strict=True)]
        previous = sum(
            Fraction(a * 200, 200 + 2 * r[1] + offset)
            for r, a in zip(facts, areas, strict=True)
        )
        return sum(areas) / previous

    low = min(ratio(ends, -1) for ends in product((-1, 1), repeat=4))
    high = max(ratio(ends, 1) for ends in product((-1, 1), repeat=4))
    return low, high, ratio((0,) * 4, 0), facts[0][1], facts[0][3]


def weeks(rows, code, day):
    top = rows[code]
    if top["ready"] >= day or top["end"] > day:
        raise ValueError("unavailable anchor")
    if day - top["end"] > timedelta(days=14):
        return []
    series = [top]
    for j in (1, 2, 3):
        end = top["end"] - timedelta(weeks=j)
        batch = [
            r
            for r in rows.values()
            if r["end"] == end and r["vendor"] == top["vendor"] and r["ready"] < day
        ]
        if not batch:
            return []
        series.append(max(batch, key=lambda r: (r["listed"], r["code"])))
    return series


def collect(series):
    by = {}
    means = {}
    if series:
        for k in TARGETS:
            if all(k in r["cities"] for r in series):
                values = [r["cities"][k] for r in series]
                by[k] = total(values)
                means[k] = sum(v[1] for v in values)
    return by, means


def choose(f, seq, k, by, means):
    d = f["D"]
    p = dict.fromkeys(ARMS, d)
    p.update(N=f["N"], P=f["B"], A=f["H"])
    if k not in by:
        return p, None
    low, high, center, week, year = by[k]
    v = {
        "safe": int(low > 1) - int(high < 1),
        "center": int(center > 1) - int(center < 1),
        "week": week,
        "year": year,
    }
    flags = fixed.decide(d, seq, v, False)
    if flags["P"]:
        if flags["B"]:
            p["B"] = -d / 2
            if front.select(by, k, -direction(d))[0]:
                p["R"] = -d / 2
        if d * v["center"] < 0:
            p["C"] = -d / 2
        if d * means[k] < 0:
            p["Y"] = -d / 2
    if flags["C"]:
        p["H"] = -d / 2
    return p, v


def replay(windows, clock, book, ids, train):
    data, (pair, series, intervals, totals) = book
    out = []
    for w in prior.replay(
        windows, clock, (data, (pair, series, intervals)), ids, train
    ):
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        by, means = totals.get(t[:7], ({}, {}))
        cells = {}
        for k, c in w["cities"].items():
            seq = prices(pair[0], m, k, 12, info["issued_on"]) if k in by else None
            p, v = choose(c["forecast_pct"], seq, k, by, means)
            tag = "full" if v else "missing_city" if by else "no_complete_series"
            cells[k] = {
                **project(c, p),
                "volume": v,
                "span": tag,
                "estimate": by.get(k),
            }
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    cases = []
    counts = Counter()
    for w in rows:
        eligible = []
        for k, c in w["cities"].items():
            p = c["forecast_sign"]
            if p["P"] != p["D"]:
                eligible.append((k, p["P"], c["observed_sign"], c["estimate"]))
        for (k, s, y, a), (other, q, z, b) in combinations(eligible, 2):
            if q != s or y * z != -1:
                continue
            if not a or not b:
                tag = "missing"
            else:
                result = front.compare(a, b, y)[0]
                tag = "right" if result > 0 else "wrong" if result < 0 else "overlap"
            cases.append([w["origin"], k, other, tag])
            counts[tag] += 1
    return {**fixed.audit(rows), "matched": cases, "ordering": dict(counts)}
