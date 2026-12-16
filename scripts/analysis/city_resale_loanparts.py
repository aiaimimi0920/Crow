"""Check household long consumer credit against business and aggregate balances."""

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from . import city_resale_rolloff as trend
from . import city_resale_twinyear as yearly
from .city_direction import direction
from .city_fold_harness import project
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS
CITIES = ("北京", "青岛")


def visible(records, t, issued):
    origin = date.fromisoformat(t)
    for lag in (1, 2):
        m = str(add_months(origin, -lag))[:7]
        row = records.get(m)
        if row and row["public_by_day"] < issued:
            return m, row["columns"]
    return None, []


def decisions(columns):
    def flow(i):
        g = columns[-1][i] - columns[-2][i]
        a = 2 * g - columns[-2][i] + columns[-4][i]
        return g > 1 and a > 3, a

    consumer, a = flow(5)
    business, b = flow(6)
    quarter = False
    if len(columns) >= 7:
        g = columns[-1][5] - columns[-4][5]
        quarter = g > 1 and g - (columns[-4][5] - columns[-7][5]) > 2
    return {
        "B": consumer and a - b > 6,
        "A": consumer,
        "C": a > 3,
        "Y": flow(4)[0],
        "P": business,
        "H": flow(2)[0],
        "R": quarter,
    }


def project_parts(f, cols):
    d = f["B"]
    p = dict.fromkeys(ARMS, d)
    p.update(N=f["N"])
    if direction(d) < 0 and len(cols) >= 4:
        p.update({a: -d / 2 for a, flip in decisions(cols).items() if flip})
    return p


def replay(windows, clock, book, ids, train):
    data, (pair, series) = book
    out = []
    for w in trend.replay(windows, clock, (data, pair), ids, train):
        t = w["origin"]
        cells = {}
        for k, c in w["cities"].items():
            m, cols = (
                visible(series[k], t, clock[t]["issued_on"])
                if k in series
                else (None, [])
            )
            cells[k] = {
                **project(c, project_parts(c["forecast_pct"], cols)),
                "year_end": clock[t]["reference_month"],
                "statement": m,
            }
        out.append({"origin": t, "cities": cells})
    return out


def describe(cs):
    down = [c for c in cs if c["forecast_sign"]["D"] < 0]
    return {
        "down": len(down),
        "missed_rises": sum(c["observed_sign"] > 0 for c in down),
        "pairs": {a: paired(cs, a, "D") for a in ARMS if a not in "ND"},
    }


def audit(rows):
    results = {}
    for k in CITIES:
        cases = [
            (w["origin"], w["cities"][k])
            for w in rows
            if k in w["cities"] and w["cities"][k].get("statement")
        ]
        if not cases:
            continue
        usable = [(t, c) for t, c in cases if int(c["statement"][-2:]) >= 4]
        results[k] = {
            "freshness": dict(
                Counter(
                    "one"
                    if str(add_months(date.fromisoformat(t), -1))[:7] == c["statement"]
                    else "two"
                    for t, c in cases
                )
            ),
            "available": [
                [
                    t,
                    c["statement"],
                    c["forecast_sign"]["D"],
                    c["observed_sign"],
                    "".join(
                        a
                        for a in ARMS
                        if a not in "ND"
                        and c["forecast_sign"][a] != c["forecast_sign"]["D"]
                    ),
                ]
                for t, c in usable
            ],
            "all": describe([c for _, c in usable]),
            "before_tail": describe([c for t, c in usable if t < "2025-12"]),
        }
    return {**yearly.audit(rows), "loans": results}


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    groups = stats["joint"]["all"]["audit"]["loans"]
    for k in CITIES:
        for period in ("all", "before_tail"):
            d = groups[k][period]["pairs"]["B"]
            checks[f"credit_{k}_{period}"] = d["net"] > 0 and d["mae_delta_pp"] <= 0
    return {}
