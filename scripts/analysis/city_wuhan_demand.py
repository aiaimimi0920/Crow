"""Time-gated local new housing demand, isolated from resale outcomes."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from math import isclose

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_rolling import EPSILON_PP, Clock
from .city_size_vote import change, reconstruct
from .city_wuhan_source import BEIJING

CITY = "武汉"
Sales = dict[date, tuple[date, dict]]


def releases(rows: list[dict], clock: Clock, as_of: date) -> Sales:
    if clock not in ("publication_proxy", "retrieval"):
        raise ValueError("unexpected demand clock")
    out: Sales = {}
    for r in rows:
        month = date.fromisoformat(r["observation_month"] + "-01")
        pub, actual = (
            datetime.fromisoformat(r[k]) for k in ("published_at", "input_available_at")
        )
        if (
            pub.tzinfo is None
            or actual.tzinfo is None
            or actual < pub
            or actual.astimezone(BEIJING).date() > as_of
            or pub.astimezone(BEIJING).date() < add_months(month, 1)
            or month in out
        ):
            raise ValueError("invalid or duplicate demand release")
        stamp = actual if clock == "retrieval" else pub
        out[month] = (stamp.astimezone(BEIJING).date(), r)
    return out


def signal(sales: Sales, at: date, price_month: date) -> dict:
    visible = {m: r for m, (day, r) in sales.items() if day <= at}
    if not visible:
        return {"state": "not_yet_visible"}
    end = max(visible)
    info = {"last_observation": str(end)[:7], "available_on": str(sales[end][0])}
    if end < add_months(at.replace(day=1), -2):
        return {**info, "state": "stale"}
    span = [add_months(end, -i) for i in range(15)]
    if any(m not in visible for m in span):
        return {**info, "state": "incomplete_span"}
    if len({visible[m]["districts"] for m in span}) != 1:
        return {**info, "state": "boundary_change"}
    used = span[:3] + span[-3:]
    if not all(visible[m]["usable"] for m in used):
        return {**info, "state": "disputed"}

    def totals(start: int) -> dict:
        return {
            key: sum(visible[m][key] for m in used[start : start + 3])
            for key in ("units", "area_hundredths_m2")
        }

    recent, prior = totals(0), totals(3)
    return {
        **info,
        "state": "ready",
        "newer": end > price_month,
        "span_available_on": str(max(sales[m][0] for m in span)),
        "months": [str(m)[:7] for m in used],
        "recent": recent,
        "prior_year": prior,
        "growing": all(recent[k] > prior[k] for k in recent),
    }


def tenths(x: float) -> int:
    scaled = Decimal(str(x)) * 10
    if not scaled.is_finite() or scaled <= 0 or int(scaled) != scaled:
        raise ValueError("expected a positive monthly price index in tenths")
    return int(scaled)


def forecast(a: float, ticks: list[int], demand: dict) -> dict:
    latest, prev, first = ticks
    improved = latest * 2 > prev + first
    growing = demand["state"] == "ready" and demand["growing"]
    alt = -a / 2 if direction(a) < 0 else a
    return {
        "price_only": alt if improved else a,
        "volume_only": alt if growing else a,
        "candidate": alt if improved and growing else a,
    }


def replay(
    prices: Calendar,
    sales: Sales,
    w: dict,
    stage: str,
    as_of: date,
) -> dict:
    origin = date.fromisoformat(w["origin"])
    at = date.fromisoformat(w["issued_on"])
    base = origin.replace(day=1)
    end = add_months(base, -1 if stage == "revision" else -2)
    target = add_months(base, 6)
    if (
        stage not in ("initial", "revision", "forward")
        or origin.day != 12
        or at > as_of
        or (stage == "forward" and origin != as_of)
        or at.replace(day=1) != base
        or (
            at != origin
            if stage != "revision"
            else at <= origin or at != prices[end][0]
        )
        or w["target_month"] != str(target)[:7]
        or w["last_observation"] != str(end)[:7]
        or max((m for m, (day, _) in prices.items() if day <= at), default=None) != end
    ):
        raise ValueError("misaligned issue or price calendar")
    current = reconstruct(prices, end, at)
    if current is None:
        raise ValueError("missing or unavailable three-month price")
    ticks = [tenths(prices[add_months(end, -i)][1][CITY]) for i in range(3)]
    demand = signal(sales, at, end)
    cities: dict[str, dict] = {}
    for k in TRAIN_CITIES:
        old = w["cities"][k]["forecast_pct"]
        for key in ("initial", "pivot"):
            if not isclose(old[key], current[k][key], abs_tol=EPSILON_PP, rel_tol=0):
                raise ValueError("changed price benchmark")
        a = old["initial"]
        local = (
            forecast(a, ticks, demand)
            if k == CITY
            else dict.fromkeys(("price_only", "volume_only", "candidate"), a)
        )
        values = {
            "initial": a,
            "pivot": old["pivot"],
            "previous": old["candidate"],
            **local,
        }
        cities[k] = {
            "forecast_pct": values,
            "forecast_sign": {key: direction(v) for key, v in values.items()},
        }
    # Settle only after all calls have been made. The bridge month is not a label.
    for k, c in cities.items():
        ref = w["cities"][k]
        if stage == "forward":
            if "observed_pct" in ref or "observed_sign" in ref:
                raise ValueError("outcome on an unscored forecast")
            continue
        if any(prices[add_months(target, -i)][0] > as_of for i in range(6)):
            raise ValueError("unavailable resale target")
        truth = change(prices, target, 6, k)
        if not isclose(truth, ref["observed_pct"], abs_tol=EPSILON_PP, rel_tol=0) or (
            direction(truth) != ref["observed_sign"]
        ):
            raise ValueError("resale target mismatch")
        c.update(observed_pct=ref["observed_pct"], observed_sign=direction(truth))
    return {
        **{
            key: w[key]
            for key in ("origin", "issued_on", "last_observation", "target_month")
        },
        "wuhan_latest_first_tenths": ticks,
        "demand": demand,
        "cities": cities,
    }
