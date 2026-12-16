"""Confirm a pre-existing upside watch using two contemporaneous price tables."""

from collections import defaultdict
from datetime import date
from fractions import Fraction

from . import city_resale_rolloff as trend
from . import city_resale_twinyear as yearly
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_upmass import history
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def whole(values, index, divisor):
    n = len(values) // divisor
    if not n:
        return set()
    ordered = sorted((v[index] for v in values.values()), reverse=True)
    return {k for k, v in values.items() if v[index] > ordered[n]}


def decision(watch, absolute, wide, resale, new):
    a, b = [v[-1] - v[0] >= 2 for v in (resale, new)]
    both = a and b
    fast = all(v[-1] - v[-2] >= 2 for v in (resale, new))
    return {
        "B": watch and both,
        "A": watch,
        "C": watch and a,
        "H": watch and b,
        "P": absolute and both,
        "Y": wide and both,
        "R": watch and both and fast,
    }, f"{int(a)}{int(b)}"


def replay(windows, clock, book, ids, train):
    data, pair = book
    out = []
    for w in trend.replay(windows, clock, (data, pair), ids, train):
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        scores = {}
        if t >= "2015-05":
            for k, c in w["cities"].items():
                if direction(c["forecast_pct"]["B"]) < 0:
                    scores[k] = history(prices(pair[0], m, k, 27, info["issued_on"]))
        watch = whole(scores, 0, 16)
        absolute = whole(scores, 3, 16)
        wide = whole(scores, 0, 4)
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            d = f["B"]
            p = dict.fromkeys(ARMS, d)
            p.update(N=f["N"])
            label = None
            if k in wide or k in absolute:
                a, b = [prices(cal, m, k, 4, info["issued_on"]) for cal in pair]
                flags, tag = decision(k in watch, k in absolute, k in wide, a, b)
                p.update({arm: -d / 2 for arm, flip in flags.items() if flip})
                if k in watch:
                    label = tag
            cells[k] = {
                **project(c, p),
                "year_end": info["reference_month"],
                "confirmation": label,
            }
        out.append({"origin": t, "cities": cells})
    return out


def review(rows, drop):
    groups = defaultdict(list)
    monthly = []
    expected = Fraction()
    for w in rows:
        watch = {
            k: c
            for k, c in w["cities"].items()
            if k not in drop and c.get("confirmation")
        }
        for c in watch.values():
            groups[c["confirmation"]].append(c)
        all_cases = list(watch.values())
        selected = [c for c in all_cases if c["confirmation"] == "11"]
        if watch:
            expected += Fraction(
                len(selected) * paired(all_cases, "A", "D")["net"], len(watch)
            )
        monthly.append(paired(selected, "B", "D")["net"])
    confirmed = groups.get("11", [])
    return {
        "cells": {tag: paired(cs, "A", "D") for tag, cs in groups.items()},
        "chosen": paired(confirmed, "B", "D"),
        "large": sum(c["observed_pct"] >= 1 for c in confirmed),
        "expected": str(expected),
        "without_month": sum(monthly) - max([0, *monthly]),
        "without_half": sum(monthly)
        - max([0, *[sum(monthly[i : i + 6]) for i in range(len(rows) - 5)]]),
    }


def audit(rows):
    return {
        **yearly.audit(rows),
        "signals": {
            "all": review(rows, set()),
            "late": review([w for w in rows if w["origin"] >= "2023-09"], set()),
            "outside": review(rows, {"北京", "深圳"}),
        },
    }


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    z = stats["joint"]["all"]["audit"]["signals"]
    a = z["all"]
    v = a["chosen"]
    checks["confirmed_net"] = v["net"] > 0 and v["mae_delta_pp"] <= 0
    checks["confirmed_selection"] = v["net"] > Fraction(a["expected"])
    checks["confirmed_stability"] = (
        min(z["outside"]["chosen"]["net"], a["without_half"]) > 0
    )
    return {}
