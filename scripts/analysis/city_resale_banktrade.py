"""Vote only on sessions where a sector took an above-median share of turnover."""

from bisect import bisect_left
from datetime import date
from fractions import Fraction
from itertools import pairwise
from statistics import median

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_paired_study import month_counts
from .city_resale_banktrade_source import BANK
from .city_resale_daycapture import local, sign
from .city_resale_flatfill import history
from .city_resale_historyfloor import limits
from .city_resale_yearmean import update


def count(days, sector, broad):
    votes = [
        sign(sector[b][0] * broad[a][0] - sector[a][0] * broad[b][0])
        for a, b in pairwise(days)
    ]
    scores = {"all": sum(votes)}
    for j, key in ((1, "amount"), (2, "volume")):
        shares = [Fraction(sector[d][j]) / Fraction(broad[d][j]) for d in days[1:]]
        mid = median(shares)
        use = [v for v, r in zip(votes, shares, strict=True) if r > mid]
        scores[key] = sum(use)
        scores[key + "_days"] = len(use)
    return scores


def snapshot(dates, data, issued):
    at = date.fromisoformat(issued)
    if at > dates[-1]:
        raise ValueError("quotes ended before issue")
    i = bisect_left(dates, at)
    if i < 64:
        return {"skip": "history"}
    days = dates[i - 64 : i]
    if any((d.year, d.month) == (2016, 11) for d in days):
        return {"skip": "conflict"}
    return {
        "start": str(days[0]),
        "stop": str(days[-1]),
        "bank": count(days, data[BANK], data["399317"]),
        "property": count(days, data["399393"], data["399317"]),
    }


def flags(j, change, q):
    if not j or "skip" in q:
        return ""

    def against(key):
        return tuple(j * q[a][key] < 0 for a in ("property", "bank"))

    a, b = against("amount")
    own = change == -j
    yes = (
        a and b and own,
        a and own,
        b and own,
        all(against("all")) and own,
        all(against("volume")) and own,
        a and b,
        a or b,
    )
    return "".join(k for k, v in zip("PABCDVW", yes, strict=True) if v)


def replay(g, cal, lag, dates, data):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        q = snapshot(dates, data, w["issued_on"])
        months = [add_months(m, i) for i in range(-5, 1)]
        rows = []
        if "skip" not in q:
            if any(str(cal[d][0]) > w["issued_on"] for d in months):
                raise ValueError("local price not available")
            rows = [cal[d][1] for d in months]
        cells = {}
        for k, c in w["cities"].items():
            change = local(rows, k) if rows else None
            actions = flags(c["forecast_sign"]["J"], change, q)
            cells[k] = {**update(c, actions), "change": change}
        tape.append({**w, "plans": q, "cities": cells})
    return tape


def stronger(z):
    scores = z["all"]["scores"]
    return all(scores["P"]["hits"] > scores[a]["hits"] for a in "ABC")


def scope(seq, members, arms="PABCDVW"):
    days = tuple(w["origin"] for w in seq)
    draws = {str(q): month_counts(days, q) for q in (12, 24)}
    rows = [[w["cities"][k] for k in members] for w in seq]
    gains = np.array(
        [
            [c["forecast_sign"]["J"] * c["observed_sign"] == -1 for c in row]
            for row in rows
        ]
    )
    out = {}
    for a in arms:
        actions = np.array([[a in c["flags"] for c in row] for row in rows])
        out[a] = {**limits(days, actions & gains, draws), "actions": int(actions.sum())}
    return out
