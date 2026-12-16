"""Estimate the fraction of a city's old guarded trends realized over six months."""

from __future__ import annotations

from collections import Counter
from datetime import date
from math import expm1, fsum, log1p
from statistics import mean

from src.analysis.six_month.contracts import TRAIN_CITIES

from .city_candidates import MIN_MATURE, ZERO_LOG, _mature
from .city_rolling import EPSILON_PP, HORIZON

MIN_SIGNAL_PCT = 0.1
PRIOR_WEIGHT = 0.5
PRIOR_WINDOWS = 2
POLICIES = ("flat", "drift", "guard", "half_guard", "adaptive", "realization")


def fit(selected: list[dict], city: str) -> dict:
    """Only mature outcomes from a single clock and schedule; no per-row y/x."""
    origins = []
    xx, xy = [], []
    for w in selected:
        c = w["cities"][city]
        trend = c["scenario_pct"]["guard"]
        if abs(trend) < MIN_SIGNAL_PCT - EPSILON_PP:
            continue
        x = log1p(trend / 100)
        y = log1p(c["observed_pct"] / 100)
        origins.append(w["origin"])
        xx.append(x * x)
        xy.append(x * y)
    enough = len(xx) >= MIN_MATURE
    penalty = PRIOR_WINDOWS * mean(xx) if enough else None
    weight = PRIOR_WEIGHT
    if penalty is not None:
        raw = (fsum(xy) + PRIOR_WEIGHT * penalty) / (fsum(xx) + penalty)
        weight = min(1.0, max(0.0, raw))
    return {
        "fit_origins": origins,
        "n": len(origins),
        "sufficient": enough,
        "sum_xx": fsum(xx),
        "sum_xy": fsum(xy),
        "penalty": penalty,
        "weight": weight,
    }


def _cell(fitted: dict, current: dict) -> dict:
    # Construct the estimate before consulting any current-window outcome.
    scenarios = {k: current["scenario_pct"][k] for k in POLICIES if k != "realization"}
    if current["reverse"] or abs(current["median_log"]) <= ZERO_LOG:
        status = "guarded_or_flat"
    elif not fitted["sufficient"]:
        status = "insufficient_history"
    else:
        status = "estimated"
    scenarios["realization"] = (
        100 * expm1(fitted["weight"] * HORIZON * current["median_log"])
        if status == "estimated"
        else scenarios["half_guard"]
    )
    target = current["observed_pct"]
    return {
        **fitted,
        "status": status,
        "scenario_pct": scenarios,
        "observed_pct": target,
        "errors_pp": None
        if target is None
        else {k: abs(v - target) for k, v in scenarios.items()},
    }


def calibrate(windows: list[dict]) -> list[dict]:
    """The inputs are one ordered panel produced by city_adaptive.expand."""
    results: list[dict] = []
    for w in windows:
        if results and w["origin"] <= results[-1]["origin"]:
            raise ValueError("expected ordered unique origins")
        if w["status"] not in ("paired", "target_unavailable"):
            results.append(dict(w))
            continue
        selected = _mature(results, date.fromisoformat(w["origin"]))
        # Reuse the baseline proxy rather than our own fitted estimates when
        # calibrating later dates. Never fold a previous prediction into x.
        fits = {city: fit(selected, city) for city in TRAIN_CITIES}
        cells = {city: _cell(fits[city], w["cities"][city]) for city in TRAIN_CITIES}
        results.append(
            {
                **w,
                "mature_nonoverlapping_origins": [p["origin"] for p in selected],
                "cities": cells,
            }
        )
    return results


def _errors(cells: list[dict]) -> dict:
    delta = [
        c["errors_pp"]["realization"] - c["errors_pp"]["half_guard"] for c in cells
    ]
    better = sum(d < -EPSILON_PP for d in delta)
    worse = sum(d > EPSILON_PP for d in delta)
    return {
        "n": len(cells),
        "mae_pp": {
            k: mean(c["errors_pp"][k] for c in cells) if cells else None
            for k in POLICIES
        },
        "realization_minus_half_guard_pp": mean(delta) if delta else None,
        "better": better,
        "worse": worse,
        "tied": len(cells) - better - worse,
    }


def _metrics(cells: list[dict]) -> dict:
    applied = [c for c in cells if c["status"] == "estimated"]
    return {
        **_errors(cells),
        "mode_counts": dict(Counter(c["status"] for c in cells)),
        "estimated_only": _errors(applied),
        "mean_fitted_weight": mean(c["weight"] for c in applied) if applied else None,
    }


def summarize(windows: list[dict]) -> dict:
    paired = [w for w in windows if w["status"] == "paired"]
    return {
        "origin_counts": dict(Counter(w["status"] for w in windows)),
        "overall": _metrics([c for w in paired for c in w["cities"].values()]),
        "by_city": {
            city: _metrics([w["cities"][city] for w in paired]) for city in TRAIN_CITIES
        },
        "nonoverlapping_phases": {
            f"{i:02d}/{i + HORIZON:02d}": _metrics(
                [
                    c
                    for w in paired
                    if (date.fromisoformat(w["origin"]).month - i) % HORIZON == 0
                    for c in w["cities"].values()
                ]
            )
            for i in range(1, HORIZON + 1)
        },
    }
