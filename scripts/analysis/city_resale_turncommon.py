"""Pair cities on exactly the same eligible weeks, never on future outcomes."""

from datetime import timedelta
from fractions import Fraction
from itertools import combinations, product

from . import city_resale_turntotal as prior
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_turnfront import compare
from .city_resale_turnspan import audit as span_audit
from .run_city_resale_turnspan_source import TARGETS

ARMS = prior.ARMS
PAIRS = prior.PAIRS
extra_checks = prior.extra_checks


def collect(rows, code, day):
    top = rows[code]
    if top["ready"] >= day or top["end"] > day:
        raise ValueError("unavailable anchor")
    if day - top["end"] > timedelta(days=14):
        return {}
    out = {k: {0: v} for k, v in top["cities"].items()}
    for j in (1, 2, 3):
        end = top["end"] - timedelta(weeks=j)
        batch = [
            r
            for r in rows.values()
            if r["end"] == end and r["vendor"] == top["vendor"] and r["ready"] < day
        ]
        if batch:
            selected = max(batch, key=lambda r: (r["listed"], r["code"]))
            for k, history in out.items():
                if k in selected["cities"]:
                    history[j] = selected["cities"][k]
    return out


def matched(a, b):
    common = sorted(a.keys() & b.keys())
    if not common or common[0] != 0 or len(common) < 3:
        return common, None, None

    def measure(facts):
        parts = [facts[j] for j in common]
        if len(parts) == 4:
            return prior.total(parts)
        return triple(parts)

    return common, measure(a), measure(b)


def triple(parts):
    def ratio(ends, offset):
        areas = [2 * r[0] + s for r, s in zip(parts, ends, strict=True)]
        old = sum(
            Fraction(a * 200, 200 + 2 * r[1] + offset)
            for r, a in zip(parts, areas, strict=True)
        )
        return sum(areas) / old

    return (
        min(ratio(e, -1) for e in product((-1, 1), repeat=3)),
        max(ratio(e, 1) for e in product((-1, 1), repeat=3)),
        ratio((0, 0, 0), 0),
        parts[0][1],
        parts[0][3],
    )


def votes(by, k, side):
    wins = central = n = 0
    for other in by:
        if other != k:
            _, a, b = matched(by.get(k, {}), by[other])
            if a:
                result = compare(a, b, side)
                n += 1
                wins += int(result[0] > 0)
                central += int(result[1] > 0)
    return n, wins, central


def choose(f, by, k):
    d = f["D"]
    p = dict.fromkeys(ARMS, d)
    p.update(N=f["N"], P=f["P"], A=f["B"])
    if p["P"] == d and p["A"] == d:
        return p, None
    n, w, c = votes(by, k, -direction(d))
    if n >= 3:
        if 3 * w >= 2 * n:
            p.update(B=p["P"], R=p["A"])
        if 3 * c >= 2 * n:
            p["C"] = p["P"]
        if w == n:
            p["H"] = p["P"]
        if 2 * w > n:
            p["Y"] = p["P"]
    return p, [n, w, c]


def replay(windows, clock, book, ids, train):
    data, (pair, series, intervals, totals, rolling) = book
    out = []
    for w in prior.replay(
        windows, clock, (data, (pair, series, intervals, totals)), ids, train
    ):
        t = w["origin"]
        by = rolling.get(t[:7], {})
        cells = {}
        for k, c in w["cities"].items():
            f, v = choose(c["forecast_pct"], by, k)
            cells[k] = {**project(c, f), "votes": v, "history": by.get(k, {})}
        out.append({"origin": t, "cities": cells})
    return out


def paired_rows(rows, arm):
    log = []
    for w in rows:
        eligible = []
        for k, c in w["cities"].items():
            p = c["forecast_sign"]
            if p[arm] != p["D"]:
                eligible.append((k, p[arm], c["observed_sign"], c["history"]))
        for (k, s, y, a), (other, q, z, b) in combinations(eligible, 2):
            if s != q or y * z != -1:
                continue
            overlap, x, u = matched(a, b)
            result = compare(x, u, y)[0] if x else None
            log.append(
                {
                    "t": w["origin"],
                    "weeks": overlap,
                    "order": result,
                    "cities": {
                        name: list(map(float, stats[:3])) if stats else None
                        for name, stats in ((k, x), (other, u))
                    },
                }
            )
    return log


def audit(rows):
    calls = []
    for w in rows:
        for k, c in w["cities"].items():
            if k in TARGETS and c.get("votes"):
                calls.append([w["origin"], k, *c["votes"]])
    return {
        **span_audit(rows),
        "calls": calls,
        "matches": {arm: paired_rows(rows, arm) for arm in "PA"},
    }
