"""Rate changes observed by issue day, paired with the existing household credit test."""

from __future__ import annotations

from datetime import date, datetime
from itertools import pairwise
from math import isclose

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_calibration_panel import Calendar
from .city_credit import signal
from .city_direction import direction
from .city_rolling import EPSILON_PP, Clock
from .city_size_vote import change, reconstruct
from .city_wuhan_demand import tenths
from .market_release_2026 import BEIJING

SWITCH = date(2019, 10, 8)
Rates = dict[str, list[tuple[date, date, int]]]


def rate_calendar(rows: list[dict], clock: Clock, as_of: date) -> Rates:
    if clock not in ("retrieval", "publication_proxy"):
        raise ValueError("unexpected financing clock")
    out: Rates = {"benchmark": [], "lpr": []}
    for r in rows:
        day = date.fromisoformat(r["effective_or_quote_day"])
        taken = datetime.fromisoformat(r["input_available_at"])
        group = out[r["series"]]
        if (
            taken.tzinfo is None
            or not day <= taken.astimezone(BEIJING).date() <= as_of
            or (group and day <= group[-1][0])
            or (
                r["series"] == "lpr"
                and group
                and day.replace(day=1) != add_months(group[-1][0].replace(day=1), 1)
            )
        ):
            raise ValueError("invalid financing calendar")
        known = taken.astimezone(BEIJING).date() if clock == "retrieval" else day
        group.append((day, known, r["annual_bp"]))
    return out


def policy(rates: Rates, at: date) -> dict:
    name = "benchmark" if at < SWITCH else "lpr"
    rows = [(day, known, bp) for day, known, bp in rates[name] if day <= at]
    if not rows or any(known > at for _, known, _ in rows):
        return {"series": name, "state": "unavailable", "cut": False}
    day, known, bp = rows[-1]
    base = {
        "series": name,
        "latest": str(day),
        "available_on": str(known),
        "annual_bp": bp,
    }
    lower = add_months(at, -6)
    for (when, _, new), (_, _, old) in pairwise(reversed(rows)):
        if when <= lower or (name == "lpr" and when < SWITCH):
            break
        if old != new:
            return {
                **base,
                "state": "cut" if new < old else "hike",
                "cut": new < old,
                "event": str(when),
                "change_bp": new - old,
            }
    return {**base, "state": "unchanged", "cut": False}


def predict(
    prices: Calendar,
    end: date,
    at: date,
    trend: dict[str, float],
    rate: dict,
    credit: dict,
) -> dict:
    market = reconstruct(prices, end, at)
    if (
        not market
        or max((m for m, (d, _) in prices.items() if d <= at), default=None) != end
    ):
        raise ValueError("unavailable price input")
    good = credit["state"] == "usable" and credit["sign"] > 0
    cheap = rate["cut"]
    out = {}
    for k in TRAIN_CITIES:
        ticks = [tenths(prices[add_months(end, -i)][1][k]) for i in range(3)]
        improving = 2 * ticks[0] > ticks[1] + ticks[2]
        a = trend[k]
        if not isclose(market[k]["initial"], a, abs_tol=EPSILON_PP, rel_tol=0) or (
            direction(a) != direction(market[k]["initial"])
        ):
            raise ValueError("benchmark drift")
        alt = -a / 2 if direction(a) < 0 else a
        values = {
            "initial": a,
            "rate_only": alt if cheap else a,
            "credit_only": alt if good else a,
            "candidate": alt if cheap and good else a,
            "with_price": alt if cheap and good and improving else a,
        }
        out[k] = {"improving": improving, "forecast_pct": values}
    return out


def replay(
    prices: Calendar,
    rates: Rates,
    credit: dict,
    w: dict,
    stage: str,
    as_of: date,
) -> dict:
    origin = date.fromisoformat(w["origin"])
    at = date.fromisoformat(w["issued_on"])
    month = origin.replace(day=1)
    end = add_months(month, -1 if stage == "revision" else -2)
    target = add_months(month, 6)
    if (
        stage not in ("initial", "revision", "forward")
        or origin.day != 12
        or at > as_of
        or (stage == "forward" and origin != as_of)
        or at.replace(day=1) != month
        or (
            at != origin
            if stage != "revision"
            else at <= origin or at != prices[end][0]
        )
        or w["last_observation"] != str(end)[:7]
        or w["target_month"] != str(target)[:7]
    ):
        raise ValueError("unmatched financing origin")
    rate = policy(rates, at)
    impulse = signal(credit, at)
    trend = {k: w["cities"][k]["forecast_pct"]["initial"] for k in TRAIN_CITIES}
    cities = predict(prices, end, at, trend, rate, impulse)
    for k, c in cities.items():
        old = w["cities"][k]
        values = c["forecast_pct"]
        values.update(
            pivot=old["forecast_pct"]["pivot"],
            previous=old["forecast_pct"]["candidate"],
        )
        c["forecast_sign"] = {key: direction(v) for key, v in values.items()}
        if stage == "forward":
            if "observed_pct" in old or "observed_sign" in old:
                raise ValueError("unexpected forward outcome")
            continue
        if any(prices[add_months(target, -i)][0] > as_of for i in range(6)):
            raise ValueError("unavailable financing label")
        y = change(prices, target, 6, k)
        if not isclose(y, old["observed_pct"], abs_tol=EPSILON_PP, rel_tol=0) or (
            direction(y) != old["observed_sign"]
        ):
            raise ValueError("financing target changed")
        c.update(observed_pct=old["observed_pct"], observed_sign=old["observed_sign"])
    return {
        **{
            key: w[key]
            for key in ("origin", "issued_on", "last_observation", "target_month")
        },
        "rate": rate,
        "credit": impulse,
        "cities": cities,
    }
