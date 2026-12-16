"""Separate a fading local price record from a common housing shock."""

from collections import defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from . import city_resale_rolloff as trend
from . import city_resale_twinyear as yearly
from .city_direction import direction
from .city_fold_harness import project

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS
extra_checks = yearly.extra_checks


def record(resale, new):
    if len(resale) != 26 or len(new) != 26:
        raise ValueError("expected 24 prior months and a pair")
    shock = resale[-2] - 1000
    s = direction(shock)
    a = abs(shock)
    prior = [s * (v - 1000) for v in resale[:-2]]
    if not s or a <= max(prior):
        return None
    new_move = s * (new[-2] - 1000)
    gap = new_move - max(s * (v - 1000) for v in new[:-2]) if new_move > 0 else 0
    curr = s * (resale[-1] - 1000)
    return {
        "side": s,
        "strict": a > max(prior) + 1,
        "absolute": a > max(map(abs, prior)) + 1,
        "new_gap": gap,
        "faded": 2 * (2 * curr + 1) < 2 * a - 1,
        "reverse": curr < 0,
        "central": 2 * curr < a,
    }


def decide(f, r):
    d = f["B"]
    p = dict.fromkeys(ARMS, d)
    p["N"] = f["N"]
    if not r or r["side"] != direction(d):
        return p
    common = r["new_gap"] > 1
    slow = r["faded"] and r["strict"]
    main = slow and not common
    checks = {
        "B": main,
        "A": slow,
        "C": slow and common,
        "Y": r["strict"] and r["reverse"] and not common,
        "P": r["strict"],
        "H": main and r["absolute"],
        "R": r["central"] and r["new_gap"] <= 0,
    }
    p.update({a: -d / 2 for a, flag in checks.items() if flag})
    return p


def replay(windows, clock, book, ids, train):
    data, pair = book
    out = []
    first = add_months(min(pair[0]), 25)
    for w in trend.replay(windows, clock, (data, pair), ids, train):
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        cells = {}
        for k, c in w["cities"].items():
            r = None
            if m >= first:
                r = record(
                    *(trend.prices(cal, m, k, 26, info["issued_on"]) for cal in pair)
                )
            cells[k] = {
                **project(c, decide(c["forecast_pct"], r)),
                "shock": r,
                "year_end": info["reference_month"],
            }
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    by = defaultdict(lambda: [0, 0, 0])
    for w in rows:
        for c in w["cities"].values():
            r = c.get("shock")
            d = c["forecast_sign"]["D"]
            y = c["observed_sign"]
            if not r or not r["strict"] or not d:
                continue
            match = "agree" if d == r["side"] else "oppose"
            pace = "fade" if r["faded"] else "other"
            side = "up" if r["side"] > 0 else "down"
            for name in (match, match + "_" + pace, match + "_" + pace + "_" + side):
                entry = by[name]
                entry[0] += 1
                entry[1] += int(y == -d)
                entry[2] += int(y == d)
    return {**yearly.audit(rows), "cross": dict(by)}
