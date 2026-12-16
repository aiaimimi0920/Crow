"""Rolling forecast of reference-market breadth, not a city-level probability."""

from __future__ import annotations

from datetime import date
from statistics import mean

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_rise_allocation import trailing

LAGS = (1, 3, 6, 12)


def signals(macro: list[dict], stocks: list[dict]) -> dict[date, list[int]]:
    result = {}
    for a, b in zip(macro, stocks, strict=True):
        day = date.fromisoformat(a["origin"])
        if (
            day.day != 12
            or str(day) != a["issued_on"]
            or any(a[k] != b[k] for k in DATES)
        ):
            raise ValueError("unmatched initial lead clock")
        e = b["equity"]
        if e and not e["start"] < e["stop"] < a["issued_on"]:
            raise ValueError("late equity close")
        votes = [a["votes"][k] for k in "SWC"]
        votes.extend([e["realty"], e["broad"]] if e is not None else [0, 0])
        key = day.replace(day=1)
        if key in result or any(x not in (-1, 0, 1) for x in votes):
            raise ValueError("invalid monthly lead")
        result[key] = votes
    return result


def breadth(ref: Calendar, m: date, at: date) -> list[float]:
    basket = [trailing(ref, m, at, k) for k in BASKET]
    return [
        mean(direction(r[i] - 1000**lag) for r in basket) for i, lag in enumerate(LAGS)
    ]


def estimate(x: list[list[float]], y: list[float], row: list[float], size: int) -> dict:
    design = np.array(x)[:, :size]
    beta = np.linalg.solve(design.T @ design + 12 * np.eye(size), design.T @ y)
    raw = float(beta @ row[:size])
    return {"weights": beta.tolist(), "value": max(-1.0, min(1.0, raw))}


def roll(
    ref: Calendar, leads: dict[date, list[int]], stage: str, last: date
) -> dict[date, dict]:
    lag = {"initial": 2, "revision": 1}[stage]
    start = add_months(min(ref), 11)
    features: dict[date, list[float]] = {}
    x, y = [], []
    fits = {}
    for m in sorted(ref):
        if not start <= m <= last:
            continue
        origin = add_months(m, lag)
        at = origin.replace(day=12) if lag == 2 else ref[m][0]
        if at.replace(day=1) != origin or at.day < 12:
            raise ValueError("lead clock mismatch")
        row = breadth(ref, m, at) + leads[origin]
        features[m] = row
        end = add_months(m, -1)
        source = add_months(end, -6 - lag)
        if source < start:
            continue
        ready = ref[end][0]
        if ready >= ref[m][0] or ready > at:
            raise ValueError("late training outcome")
        x.append(features[source])
        y.append(breadth(ref, end, ready)[2])
        if len(y) >= 36:
            fits[m] = {
                "end": str(end),
                "ready": str(ready),
                "n": len(y),
                "features": row,
                "full": estimate(x, y, row, 9),
                "price": estimate(x, y, row, 4),
            }
    return fits


def decide(c: dict, fit: dict | None) -> dict:
    pct = {k: c["forecast_pct"][k] for k in "UQTDZ"}
    z = pct["Z"]
    pct.update(dict.fromkeys("BMNX", z))
    s = direction(z)
    if fit and s:
        market = fit["full"]["value"]
        local = c["ranks"]["M"]
        for k, v in (
            ("B", market + local),
            ("M", fit["price"]["value"] + local),
            ("N", market),
            ("X", market + local),
        ):
            if direction(v) == -s and (k == "X" or direction(pct["U"]) == -s):
                pct[k] = -z / 2
    return {
        "ranks": c["ranks"],
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(w: dict, fits: dict[date, dict]) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    f = fits.get(m)
    prior = w["fit"]
    if (f is None) != (prior is None) or (
        f
        and (
            f["ready"] > w["issued_on"]
            or f["features"][2] != prior["market"]
            or any(f[k] != prior[k] for k in ("n", "ready", "end"))
        )
    ):
        raise ValueError("different rank and market history")
    return {
        **{k: w[k] for k in DATES},
        "cities": {k: decide(c, f) for k, c in w["cities"].items()},
    }


def evaluate(ref: Calendar, rows: list[dict], fits: dict[date, dict]) -> dict:
    months = []
    for w in rows:
        m = date.fromisoformat(w["reference_month"] + "-01")
        if m not in fits:
            continue
        f = fits[m]
        target = date.fromisoformat(w["target_month"] + "-01")
        ready = ref[target][0]
        if ready <= target or target != add_months(
            date.fromisoformat(w["origin"]).replace(day=1), 6
        ):
            raise ValueError("invalid market target")
        actual = breadth(ref, target, ready)[2]
        predicted = {k: f[k]["value"] for k in ("full", "price")}
        predicted.update(half=f["features"][2], latest=f["features"][0])
        months.append(
            {
                "origin": w["origin"],
                **f,
                "actual": actual,
                "label_ready": str(ready),
                "share_error_pp": {
                    k: 50 * abs(v - actual) for k, v in predicted.items()
                },
            }
        )
    if len(months) != len(fits) or len(months) < 70:
        raise ValueError("missing reference scores")
    return {
        "months": months,
        **{
            period: {
                k: mean(r["share_error_pp"][k] for r in subset)
                for k in months[0]["share_error_pp"]
            }
            for period, subset in (("fitted", months), ("recent", months[-70:]))
        },
    }
