"""Point-in-time local household loan balances against same-month national flows."""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from statistics import median

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_credit import BREAKS, signal
from .city_direction import direction
from .city_paired_study import summarize
from .city_rebound import PAIRS
from .city_relative import GAP
from .city_size_vote import change
from .city_turn_gate import score

CITY = "北京"
Series = dict[date, tuple[date, dict]]
# March 2026 explicitly announces the revision. Do not mix earlier originals with it.
CUTS = (*BREAKS, date(2025, 1, 1), date(2026, 3, 1))


def local(loans: Series, at: date) -> dict:
    visible = {m: r for m, (d, r) in loans.items() if d < at}
    if not visible:
        return {"state": "unavailable", "sign": 0}
    e = max(visible)
    info = {"month": str(e)[:7], "public_on": str(loans[e][0]), "sign": 0}
    if e < add_months(at.replace(day=1), -2):
        return {**info, "state": "stale"}
    span = [add_months(e, -i) for i in range(16)]
    if any(m not in visible for m in span):
        return {**info, "state": "incomplete"}
    if any(span[-1] < cut <= e for cut in CUTS):
        return {**info, "state": "scope_break"}
    a, b, c, d = (visible[span[i]]["rmb_long_hundredths_yi"] for i in (0, 3, 12, 15))
    delta = a - b - c + d
    side = int(delta > 2) - int(delta < -2)
    return {
        **info,
        "state": "usable" if side else "rounding",
        "sign": side,
        "public_by": str(max(loans[m][0] for m in span)),
        "recent_hundredths_yi": a - b,
        "prior_hundredths_yi": c - d,
        "delta_hundredths_yi": delta,
    }


def evidence(
    prices: Calendar, ref: Calendar, loans: Series, national: Series, m: date, at: date
) -> dict:
    bj = local(loans, at)
    if not bj["sign"]:
        return {"local": bj, "state": bj["state"]}
    e = date.fromisoformat(bj["month"] + "-01")
    info: dict = {
        "local": bj,
        "newer": e > m,
        "lead_months": (e.year - m.year) * 12 + e.month - m.month,
    }
    if e not in national or national[e][0] >= at:
        return {**info, "state": "national_unreleased"}
    china = signal(
        {k: v for k, v in national.items() if k <= e}, at - timedelta(days=1)
    )
    if china["month"] != bj["month"]:
        raise ValueError("unmatched credit endpoints")
    info["national"] = china
    if not china["sign"]:
        return {**info, "state": "national_" + china["state"]}
    for cal in (prices, ref):
        for i in range(3):
            day = add_months(m, -i)
            if day not in cal or cal[day][0] > at:
                return {**info, "state": "price_unavailable"}
    spread = change(prices, m, 3, CITY) - median(change(ref, m, 3, k) for k in BASKET)
    return {**info, "state": "ready", "spread_pp": spread}


def decide(old: dict, info: dict | None) -> dict:
    pct = {k: old[k] for k in "UFAQ"}
    q = pct["Q"]
    flips = dict.fromkeys("BTSMN", False)
    if info and info["state"] == "ready":
        bj = info["local"]["sign"]
        cn = info["national"]["sign"]
        against = bj * direction(q) < 0
        relative = direction(info["spread_pp"]) * direction(q) < 0
        flips = {
            "B": against and relative and bj * cn < 0,
            "T": against and bj * cn < 0,
            "S": against,
            "M": against and relative,
            "N": cn * direction(q) < 0,
        }
    pct.update({k: -q / 2 if flip else q for k, flip in flips.items()})
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
    }


def project(
    prices: Calendar,
    ref: Calendar,
    loans: Series,
    national: Series,
    stage: str,
    w: dict,
) -> dict:
    origin = date.fromisoformat(w["origin"])
    at = date.fromisoformat(w["issued_on"])
    first = origin.replace(day=1)
    m = add_months(first, -GAP[stage])
    if (
        origin.day != 12
        or not origin <= at < add_months(first, 1)
        or (at == origin) != (stage == "initial")
        or str(m)[:7] != w["reference_month"]
        or prices[m][0] > at
        or (stage == "revision" and prices[m][0] != at)
        or w["target_month"] != str(add_months(first, 6))[:7]
        or w["cities"].keys() != set(TRAIN_CITIES)
    ):
        raise ValueError("changed Beijing schedule or panel")
    info = evidence(prices, ref, loans, national, m, at)
    return {
        **{k: w[k] for k in DATES},
        "signal": info,
        "cities": {
            c: decide(x["forecast_pct"], info if c == CITY else None)
            for c, x in w["cities"].items()
        },
    }


def diagnostics(rows: list[dict]) -> dict:
    states: Counter[str] = Counter()
    eligible: Counter[str] = Counter()
    misses: Counter[str] = Counter()
    lead: Counter[str] = Counter()
    by_vote: dict[str, Counter] = {}
    for w in rows:
        s = w["signal"]
        c = w["cities"][CITY]
        q = c["forecast_sign"]["Q"]
        y = c["observed_sign"]
        states[s["state"]] += 1
        if "lead_months" in s:
            lead[str(s["lead_months"])] += 1
        conditions = {
            "all": True,
            "local": bool(s["local"]["sign"]),
            "newer": s.get("newer", False),
        }
        ready = s["state"] == "ready"
        conditions["paired"] = ready
        if ready:
            side = s["local"]["sign"]
            same = side == s["national"]["sign"]
            key = ("same" if same else "different") + ("_up" if side > 0 else "_down")
            group = by_vote.setdefault(key, Counter())
            group["n"] += 1
            group["actual_up" if y > 0 else "actual_down" if y < 0 else "flat"] += 1
            group["q_wrong"] += int(q != y)
            conditions["disagree"] = not same
            conditions["local_opposes"] = q * side < 0
            conditions["local_only_opposes"] = not same and q * side < 0
            conditions["changed"] = q != c["forecast_sign"]["B"]
        for label, valid in conditions.items():
            if valid:
                eligible[label] += 1
                misses[label] += int(q != y)
    return {
        "states": dict(states),
        "local_lead_months": dict(lead),
        "eligible": dict(eligible),
        "q_misses": dict(misses),
        "votes": by_vote,
    }


def evaluate(
    prices: Calendar,
    ref: Calendar,
    loans: Series,
    national: Series,
    stage: str,
    prior: dict,
) -> dict:
    windows = prior["windows"]
    calls = [project(prices, ref, loans, national, stage, w) for w in windows]
    rows = [score(prices, c, w) for c, w in zip(calls, windows, strict=True)]
    out: dict = {"windows": rows, "primary": {}, "beijing": {}}
    for key, group in (("all", rows), ("matched", rows[-156:]), ("recent", rows[-70:])):
        panel = summarize(group, PAIRS)
        if any(panel["scores"][k] != prior[key]["scores"][k] for k in "UFAQ"):
            raise ValueError("changed reference scores")
        out["primary"][key] = panel
        city = [{**w, "cities": {CITY: w["cities"][CITY]}} for w in group]
        out["beijing"][key] = {
            **summarize(city, PAIRS),
            "diagnostics": diagnostics(group),
        }
    return out
