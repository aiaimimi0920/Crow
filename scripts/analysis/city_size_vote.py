"""Rebuild size votes and audit the earlier synchrony calls using decimal products."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from math import isclose, prod

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_breadth_source import BANDS
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_rolling import EPSILON_PP

CONTROLS = ("pivot", "market_sync", "vote_trend", "vote_pivot")


def change(cal: Calendar, end: date, count: int, city: str) -> float:
    factor = prod(
        Decimal(str(cal[add_months(end, -i)][1][city])) / 100 for i in range(count)
    )
    return float((factor - 1) * 100)


def reconstruct(cal: Calendar, end: date, at: date) -> dict | None:
    # In particular this does not even request the next observation.
    for i in range(3):
        m = add_months(end, -i)
        if m not in cal or cal[m][0] > at:
            return None
    latest = cal[end][1]
    signs = {k: (latest[k] > 100) - (latest[k] < 100) for k in TRAIN_CITIES}
    out = {}
    for k in TRAIN_CITIES:
        a = change(cal, end, 3, k)
        v = signs[k]
        votes = list(signs.values()).count(v) - 1 if v else 0
        p = -a / 2 if v * direction(a) == -1 else a
        out[k] = {
            "initial": a,
            "pivot": p,
            "candidate": p if votes >= 2 else a,
            "votes": votes,
            "last_index": latest[k],
        }
    return out


def verify(
    cal: Calendar, w: dict, current: dict | None, *, forward: bool = False
) -> None:
    base = date.fromisoformat(w["origin"]).replace(day=1)
    target = add_months(base, 6)
    end = date.fromisoformat(w["last_observation"] + "-01")
    at = date.fromisoformat(w.get("issued_on", w["origin"]))
    if (
        not current
        or target.isoformat()[:7] != w["target_month"]
        or max(m for m, (d, _) in cal.items() if d <= at) != end
        or end != add_months(base, -2 if str(at) == w["origin"] else -1)
        or (str(at) != w["origin"] and at != cal[end][0])
    ):
        raise ValueError("unmatched calendar or unavailable current inputs")
    for k, x in current.items():
        old = w["cities"][k]
        if x["votes"] != old["votes"] or x["last_index"] != old["last_index"]:
            raise ValueError("changed confirmation inputs")
        for name in ("initial", "pivot", "candidate"):
            if not isclose(
                old["forecast_pct"][name], x[name], rel_tol=0, abs_tol=EPSILON_PP
            ) or (direction(x[name]) != old["forecast_sign"][name]):
                raise ValueError("synchrony estimate mismatch")
        if forward:
            if "observed_pct" in old or "observed_sign" in old:
                raise ValueError("unexpected forward outcome")
        else:
            y = change(cal, target, 6, k)
            if not isclose(old["observed_pct"], y, rel_tol=0, abs_tol=EPSILON_PP) or (
                direction(y) != old["observed_sign"]
            ):
                raise ValueError("different six-month target")


def transfer(trend: float, groups: list[float]) -> float:
    if len(groups) != 3:
        raise ValueError("expected three size groups")
    disagree = sum(direction(g) * direction(trend) < 0 for g in groups)
    return -trend / 2 if disagree >= 2 else trend


def combine(market: dict, signals: dict) -> dict:
    if set(signals) != set(BANDS):
        raise ValueError("missing size key")
    active = all(v is not None for v in signals.values())
    out = {}
    for k in TRAIN_CITIES:
        a = market[k]["initial"]
        forecasts = {
            "initial": a,
            "pivot": market[k]["pivot"],
            "market_sync": market[k]["candidate"],
        }
        for source, policy in (
            ("initial", "vote_trend"),
            ("pivot", "vote_pivot"),
            ("candidate", "candidate"),
        ):
            forecasts[policy] = (
                transfer(a, [v[k][source] for v in signals.values()]) if active else a
            )
        out[k] = {
            "forecast_pct": forecasts,
            "forecast_sign": {key: direction(v) for key, v in forecasts.items()},
        }
    return {"cities": out, "size_ready": active, "size_estimates": signals}


def replay(
    prices: Calendar,
    bands: dict[str, Calendar],
    ws: list[dict],
    previous: dict[str, list[dict]],
    *,
    forward: bool = False,
) -> list[dict]:
    known = {b: {w["origin"]: w for w in previous[b]} for b in BANDS}
    result = []
    for w in ws:
        origin = w["origin"]
        at = date.fromisoformat(w.get("issued_on", origin))
        end = date.fromisoformat(w["last_observation"] + "-01")
        market = reconstruct(prices, end, at)
        if market is None:
            raise ValueError("incomplete aggregate")
        signals = {b: reconstruct(bands[b], end, at) for b in BANDS}
        # Keep the exact original floating-point comparators, independently checked below.
        original = {k: w["cities"][k]["forecast_pct"] for k in TRAIN_CITIES}
        pred = combine(original, signals)
        # Only after forecasting can a matched evaluation panel be consulted.
        verify(prices, w, market, forward=forward)
        matched = [origin in known[b] for b in BANDS]
        if any(matched) and not all(matched):
            raise ValueError("different size calendars")
        if all(matched):
            for b in BANDS:
                old = known[b].pop(origin)
                if (
                    old["issued_on"] != str(at)
                    or old["last_observation"] != w["last_observation"]
                ):
                    raise ValueError("different size issue time")
                verify(bands[b], old, signals[b])
        if not forward:
            for k, c in pred["cities"].items():
                for field in ("observed_pct", "observed_sign"):
                    c[field] = w["cities"][k][field]
        result.append(
            {
                **pred,
                "origin": origin,
                "issued_on": str(at),
                "target_month": w["target_month"],
                "last_observation": w["last_observation"],
                "size_scored": all(matched),
            }
        )
    if any(known.values()):
        raise ValueError("missing aggregate origins")
    return result
