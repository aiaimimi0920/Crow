"""Count recoverable wrong signs separately from deployable area signals."""

import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from fractions import Fraction
from math import fsum, prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_listgap import evaluate, gap, passes
from .city_resale_loadbridge import adverse
from .city_resale_monthly_source import CITIES
from .city_resale_stockflow import bounds, compatible
from .run_city_resale_borrow import clock

ARMS = "ABPCDH"


def monthly(reports, last_issue):
    data = {}
    for r in reports:
        if r["status"] == "no_verified_text_table":
            continue
        if r["status"] != "matched" or r["vendor"] not in ("万得", "同花顺"):
            raise ValueError("unrecognized table")
        if not r["created"]:
            continue
        m = date.fromisoformat(r["month"] + "-01")
        by = date.fromisoformat(clock(r))
        if (
            by < add_months(m, 1)
            or m in data
            or not r["rows"].keys() <= CITIES
            or min(r[k][0][:10] for k in ("pdf", "html")) <= last_issue
        ):
            raise ValueError("review area panel or availability")
        rows = {}
        for city, (level, mom, yoy) in r["rows"].items():
            if None in (level, mom, yoy):
                continue
            if (
                not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", level)
                or not all(
                    re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?%", x) for x in (mom, yoy)
                )
                or min(Fraction(x[:-1]) for x in (mom, yoy)) < -100
            ):
                raise ValueError("invalid monthly precision")
            if Fraction(level) > 0:
                rows[city] = (level, mom[:-1], yoy[:-1])
        data[m] = (by, r["vendor"], rows)
    return data


def pick(data, m, k, day, lag):
    def get(offset):
        row = data.get(add_months(m, -offset))
        if row and row[0] + timedelta(days=lag) < day and row[1] == data[m][1]:
            return row[2].get(k)
        return None

    if m not in data or not (now := get(0)):
        return None
    x, mom, yoy = now
    annual = gap(bounds(yoy), (0, 0))
    a = annual if gap(bounds(mom), (0, 0)) == annual else 0
    prev = get(1)
    prior = get(12)
    linked = bool(prev and compatible(prev[0], x, mom))
    matched = bool(
        prior
        and compatible(prior[0], x, yoy)
        and gap(bounds(x), bounds(prior[0])) == annual
        and annual
    )
    b = a if linked else 0
    last = gap(bounds(prev[2]), (0, 0)) if linked else 0
    p = b if b == -last else 0
    return {
        "vendor": data[m][1],
        "pair": "missing" if not prev else "ok" if linked else "conflict",
        "year": "missing" if not prior else "ok" if matched else "unconfirmed",
        "signals": {
            "A": a,
            "B": b,
            "P": p,
            "C": b if b == last else 0,
            "D": p if matched else 0,
            "H": p,
        },
    }


def mask(entry, base):
    if not entry:
        return ""
    return "".join(a for a in ARMS if direction(base) * entry["signals"][a] < 0)


def plan(data, tape):
    events = {}
    for t, _, cells in tape:
        day = date.fromisoformat(t)
        m = add_months(day.replace(day=1), -2)
        for k, cell in cells.items():
            info = pick(data, m, k, day, 0)
            if info is None:
                continue
            base = cell["joint"]

            events[t, k] = {
                **info,
                "origin": t,
                "city": k,
                "base": base,
                "moves": mask(info, base),
                "delayed": mask(pick(data, m, k, day, 7), base),
            }
    return events


def settle(tape, keys, events, cal, listed):
    ledger = []
    audit = defaultdict(Counter)
    for t, _, cells in tape:
        m = date.fromisoformat(t).replace(day=1)
        for k in keys:
            base = cells[k]["joint"]
            side = direction(base)
            ticks = [cal[add_months(m, i)][1][k] for i in range(1, 7)]
            y = (prod(ticks) - 10**18) / 10**16
            wrong = direction(y) * side < 0
            robust = wrong and adverse(ticks, side) > 0
            row = events.get((t, k))
            groups = ["all"]
            if (t, k) in listed:
                groups.append("listing")
            if row:
                ledger.append({**row, "target": y, "robust_wrong": robust})
                groups.append("month")
                if row["pair"] == "ok":
                    groups.append("pair")
                    if row["year"] == "ok":
                        groups.append("year")
            for name in groups:
                audit[name].update(n=1, opposite=int(wrong), robust=int(robust))
    return ledger, dict(audit)


def compare(batch, keys, events, cal, listed, ref):
    ts = [t for t, _, _ in batch]
    rows, coverage = settle(batch, keys, events, cal, listed)
    pools = defaultdict(list)
    for row in rows:
        if row["pair"] == "ok" and direction(row["base"]):
            pools[row["origin"], direction(row["base"])].append(row)
    random = fsum(
        sum("P" in r["moves"] for r in pool)
        * sum(-side * direction(r["target"]) for r in pool)
        / len(pool)
        for (_, side), pool in pools.items()
    )
    n, base = ref["n"], ref["scores"]["joint"]
    return rows, {
        "n": n,
        "base": base,
        "coverage": coverage,
        "random_net": random,
        "arms": {a: evaluate(rows, a, ts, n, base) for a in ARMS},
    }


def check(q):
    # The earlier gate compares to the single-report two-rate rule (called A here).
    z = q["all"]
    return passes({**z, "arms": {**z["arms"], "F": z["arms"]["A"]}}, q["recent"])
