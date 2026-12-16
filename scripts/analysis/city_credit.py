"""Visible PBC household credit impulse, with explicit missing and change-of-scope states."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_rolling import Clock
from .market_release_2026 import BEIJING

BREAKS = (date(2015, 1, 1), date(2023, 1, 1))


def schedule(
    sources: list[dict], as_of: date, clock: Clock
) -> dict[date, tuple[date, dict]]:
    if clock not in ("retrieval", "publication_proxy"):
        raise ValueError("unexpected credit clock")
    out: dict[date, tuple[date, dict]] = {}
    for s in sources:
        m = date.fromisoformat(s["observation_month"] + "-01")
        pub, actual = (
            datetime.fromisoformat(s[k]) for k in ("published_at", "input_available_at")
        )
        if pub.tzinfo is None or actual.tzinfo is None or not pub <= actual:
            raise ValueError("invalid credit release timestamps")
        public = pub.astimezone(BEIJING).date()
        taken = actual.astimezone(BEIJING).date()
        if taken > as_of or public < add_months(m, 1):
            raise ValueError("outside analysis cutoff")
        if out and m != add_months(next(reversed(out)), 1):
            raise ValueError("nonconsecutive credit reports")
        out[m] = (taken if clock == "retrieval" else public, s["flows"])
    return out


def _quarter(end: date, totals: dict[date, Counter[date]]) -> Counter[date] | None:
    terms = totals.get(end)
    if terms is None:
        return None
    diff = terms.copy()
    if end.month != 3:
        before = add_months(end, -3)
        if before not in totals:
            return None
        diff.subtract(totals[before])
        if end.month < 3:
            dec = date(end.year - 1, 12, 1)
            if dec not in totals:
                return None
            diff.update(totals[dec])
    return diff


def signal(calendar: dict[date, tuple[date, dict]], at: date) -> dict:
    # Preserve coefficients, including negatives. Cancel common reports before
    # applying rounding bounds rather than treating a shared cumulative twice.
    visible = {m: flows for m, (day, flows) in calendar.items() if day <= at}
    if not visible:
        return {"state": "unavailable", "sign": 0, "month": None}
    end = max(visible)
    result = {"sign": 0, "month": str(end)[:7], "visible_on": str(calendar[end][0])}
    if end < add_months(at.replace(day=1), -2):
        return {**result, "state": "stale"}
    if any(add_months(end, -14) < cut <= end for cut in BREAKS):
        return {**result, "state": "scope_break"}
    levels: dict[date, Counter[date]] = {}
    terms = {}
    for m, flows in visible.items():
        if "ytd" in flows:
            levels[m] = Counter({m: 1})
            terms[m] = flows["ytd"]
        elif "monthly" in flows:
            previous = add_months(m, -1)
            if m.month != 1 and previous not in levels:
                continue
            levels[m] = Counter() if m.month == 1 else levels[previous].copy()
            levels[m][m] += 1
            terms[m] = flows["monthly"]
    current = _quarter(end, levels)
    prior = _quarter(add_months(end, -12), levels)
    if current is None or prior is None:
        return {**result, "state": "incomplete"}

    def value(weights: Counter[date]) -> int:
        return sum(n * terms[k]["flow_yi"] for k, n in weights.items())

    delta = current.copy()
    delta.subtract(prior)
    change = value(delta)
    radius = sum(abs(n) * terms[k]["tick_yi"] for k, n in delta.items()) / 2
    sign = 1 if change > radius else -1 if change < -radius else 0
    return {
        **result,
        "state": "usable" if sign else "rounding",
        "sign": sign,
        "recent_yi": value(current),
        "year_ago_yi": value(prior),
        "delta_yi": change,
        "radius_yi": radius,
        "coefficients": {str(k)[:7]: n for k, n in sorted(delta.items()) if n},
    }


def estimate(base: float, pivot: float, credit: int) -> dict:
    a, p = direction(base), direction(pivot)
    conflict = p * credit < 0
    veto = conflict and a * p < 0
    values = {
        "three_month": base,
        "initial": pivot,
        "candidate": base if veto else pivot,
    }
    return {
        "forecast_pct": values,
        "forecast_sign": {k: direction(x) for k, x in values.items()},
        "veto": veto,
        "conflict": conflict,
    }


def attach(ws: list[dict], calendar: dict[date, tuple[date, dict]]) -> list[dict]:
    output = []
    for w in ws:
        state = signal(calendar, date.fromisoformat(w["issued_on"]))
        cities = {}
        for city, c in w["cities"].items():
            f = c["forecast_pct"]
            pred = estimate(f["initial"], f["candidate"], state["sign"])
            cities[city] = {
                **pred,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        output.append(
            {
                **w,
                "credit": state,
                "newer": state["month"] is not None
                and state["month"] > w["last_observation"],
                "cities": cities,
            }
        )
    return output
