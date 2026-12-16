"""Identify seller-price leadership from two consecutive, already published bulletins."""

from datetime import date
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from . import city_resale_dualorigin as union
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_stockflow import bounds, compatible
from .city_resale_upmass import history
from .city_resale_upturngate import whole
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def intervals(old, new):
    a, b = bounds(old[1])
    c, d = bounds(new[1])
    e, f = bounds(old[2])
    g, h = bounds(new[2])
    return ((c / b, d / a), (g - f, h - e))


def leaders(before, now):
    if before.keys() != now.keys() or len(now) != 44:
        raise ValueError("unbalanced price panel")
    pool = {k: intervals(before[k], r) for k, r in now.items()}
    return {
        k: (
            [
                4 * sum(lo > v[i][1] for v in pool.values()) >= 3 * (len(now) - 1)
                for i, (lo, _) in enumerate(row)
            ],
            row[0][0] > 1 and row[1][0] > 0,
        )
        for k, row in pool.items()
    }


def calendar(reports, tables):
    out = {}
    conflicts = {}
    catalog = {r["observation_month"]: r for r in reports if r["code"] in tables}
    for month, r in catalog.items():
        current = tables[r["code"]]
        m = date.fromisoformat(month + "-01")
        year = catalog.get(str(add_months(m, -12))[:7])
        if year:
            older = tables[year["code"]]
            conflicts[month] = [
                k
                for k, (_, v, rate) in current.items()
                if not compatible(older[k][1], v, rate)
            ]
        prev = catalog.get(str(add_months(m, -1))[:7])
        if prev and max(prev["public_by"], r["public_by"]) < r["origin"]:
            out[r["origin"]] = (
                leaders(tables[prev["code"]], current),
                prev["status"] == "late",
            )
    return out, conflicts


def watch(cells, cal, info):
    m = date.fromisoformat(info["reference_month"] + "-01")
    scores = {
        k: history(prices(cal, m, k, 27, info["issued_on"]))
        for k, c in cells.items()
        if c["forecast_sign"]["B"] < 0
    }
    return whole(scores, 0, 4)


def replay(windows, clock, book, ids, train):
    data, (base, offers) = book
    out = []
    for w in union.replay(windows, clock, (data, base), ids, train):
        t = w["origin"]
        values, late = offers.get(t, ({}, False))
        selected = watch(w["cities"], base[0][0], clock[t]) if values else set()
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            a = f["B"]
            p = dict.fromkeys(ARMS, a)
            p.update(N=f["N"], D=f["D"])
            eligible = k in values and k in selected
            if k in values and c["forecast_sign"]["B"] < 0:
                (x, y), positive = values[k]
                if x and y:
                    p["C"] = -a / 2
                if eligible:
                    if x and y:
                        p.update(B=-a / 2, R=a / 2)
                    if x:
                        p["Y"] = -a / 2
                    if y:
                        p["P"] = -a / 2
                    if positive:
                        p["H"] = -a / 2
            cells[k] = {
                **project(c, p),
                "covered": k in values,
                "watch": eligible,
                "late_prior": late,
            }
        out.append({"origin": t, "cities": cells})
    return out


def summary(rows, drop):
    periods = {}
    expectation = Fraction()
    for w in rows:
        covered = [
            c for k, c in w["cities"].items() if c.get("covered") and k not in drop
        ]
        if not covered:
            continue
        pool = [c for c in covered if c["watch"]]
        chosen = [c for c in pool if c["forecast_sign"]["B"] != c["forecast_sign"]["A"]]
        if pool:
            expectation += Fraction(
                len(chosen) * sum(c["observed_sign"] for c in pool), len(pool)
            )
        periods[w["origin"]] = {
            "covered": len(covered),
            "up": sum(c["observed_sign"] > 0 for c in covered),
            "watch": len(pool),
            "watch_up": sum(c["observed_sign"] > 0 for c in pool),
            "late_prior": covered[0]["late_prior"],
            **paired(chosen, "B", "A"),
        }
    net = sum(v["net"] for v in periods.values())
    return {
        "periods": periods,
        "expected": str(expectation),
        "net": net,
        "without_best": net - max([0] + [v["net"] for v in periods.values()]),
    }


def audit(rows):
    return {
        **yearly.audit(rows),
        "signals": summary(rows, set()),
        "outside": summary(rows, {"北京", "深圳"}),
    }


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, g in stats.items():
        q = g["all"]["pairs"]["B-A"]
        checks[name + "_ask_increment"] = q["net"] > 0 and q["mae_delta_pp"] <= 0
    z = stats["joint"]["all"]["audit"]
    v = z["signals"]
    checks["ask_select"] = v["net"] > Fraction(v["expected"])
    checks["ask_stability"] = min(z["outside"]["net"], v["without_best"]) > 0
    return {}
