"""Paired candidate diagnostics on validated city_rolling windows, never model inputs."""

from __future__ import annotations

from collections import Counter
from datetime import date
from math import expm1, isclose, log
from statistics import mean, median

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_market import LOOKBACK
from .city_rolling import EPSILON_PP, HORIZON, Bulletin, Clock

POLICIES = ("flat", "drift", "half", "guard", "half_guard", "city_choice")
MIN_MATURE = 2
ZERO_LOG = 1e-12


def _visible_on(row: Bulletin, clock: Clock) -> date:
    return row.release.available if clock == "retrieval" else row.published


def _mature(previous: list[dict], origin: date) -> list[dict]:
    """Take the latest mature target, then walk back without sharing target months."""
    selected = []
    boundary = origin.replace(day=1)
    for window in reversed(previous):
        if window["status"] != "paired" or window["mature_on"] > origin.isoformat():
            continue
        start = date.fromisoformat(window["origin"]).replace(day=1)
        if add_months(start, HORIZON) <= boundary:
            selected.append(window)
            boundary = start
    return selected


def _choose(history: list[dict], city: str) -> str:
    if len(history) < MIN_MATURE:
        return "insufficient_history_flat"
    cells = [w["cities"][city] for w in history]
    gap = mean(c["errors_pp"]["drift"] - c["errors_pp"]["flat"] for c in cells)
    return "drift" if gap < -EPSILON_PP else "flat"


def _cell(history: list[Bulletin], baseline: dict, city: str, choice: str) -> dict:
    # Latest first, ending at the last visible month, not at the origin.
    moves = [log(b.release.indices[city] / 100) for b in history]
    d = median(moves)
    h = sum(moves[:2])
    reverse = abs(d) > ZERO_LOG and abs(h) > ZERO_LOG and d * h < 0
    drift = baseline["drift_pct"]
    if not isclose(100 * expm1(HORIZON * d), drift, abs_tol=EPSILON_PP, rel_tol=0):
        raise ValueError("candidate inputs do not reproduce the frozen drift")
    half = 100 * expm1(HORIZON * d / 2)
    predictions = {
        "flat": 0.0,
        "drift": drift,
        "half": half,
        "guard": 0.0 if reverse else drift,
        "half_guard": 0.0 if reverse else half,
        "city_choice": drift if choice == "drift" else 0.0,
    }
    observed = baseline["observed_pct"]
    return {
        "recent_two_month_pct": 100 * expm1(h),
        "reverse": reverse,
        "choice": choice,
        "scenario_pct": predictions,
        "observed_pct": observed,
        "errors_pp": None
        if observed is None
        else {k: abs(v - observed) for k, v in predictions.items()},
    }


def evaluate(records: list[Bulletin], baseline: dict) -> list[dict]:
    """One clock and one schedule per call. Baselines come from the original replay."""
    clock: Clock = baseline["clock"]
    if clock not in ("retrieval", "publication_proxy"):
        raise ValueError("unknown visibility clock")
    index = {row.release.month: row for row in records}
    output: list[dict] = []
    for w in baseline["windows"]:
        origin = date.fromisoformat(w["origin"])
        if output and output[-1]["origin"] >= str(origin):
            raise ValueError("expected ascending unique origins")
        if w["status"] not in ("paired", "target_unavailable"):
            output.append(dict(w))
            continue
        last = date.fromisoformat(w["last_observation"] + "-01")
        history = [index[add_months(last, -i)] for i in range(LOOKBACK)]
        if any(_visible_on(b, clock) > origin for b in history):
            raise ValueError("history was not visible at the origin")
        selected = _mature(output, origin)
        cells = {
            city: _cell(history, w["cities"][city], city, _choose(selected, city))
            for city in TRAIN_CITIES
        }
        result = {
            "origin": str(origin),
            "last_observation": w["last_observation"],
            "status": w["status"],
            "target_month": w["target_month"],
            "choice_origins": [p["origin"] for p in selected],
            "cities": cells,
        }
        if w["status"] == "paired":
            months = [
                add_months(origin.replace(day=1), i) for i in range(1, HORIZON + 1)
            ]
            result["mature_on"] = str(max(_visible_on(index[m], clock) for m in months))
        output.append(result)
    return output


def _metrics(cells: list[dict]) -> dict:
    errors = {
        k: mean(c["errors_pp"][k] for c in cells) if cells else None for k in POLICIES
    }
    differences = {
        key: {
            k: mean(c["errors_pp"][k] - c["errors_pp"][key] for c in cells)
            if cells
            else None
            for k in POLICIES
        }
        for key in ("flat", "drift")
    }
    activated = [c for c in cells if c["reverse"]]
    return {
        "n": len(cells),
        "mae_pp": errors,
        "minus_flat_pp": differences["flat"],
        "minus_drift_pp": differences["drift"],
        "guard_triggers": len(activated),
        "guard_improved": sum(
            c["errors_pp"]["guard"] < c["errors_pp"]["drift"] - EPSILON_PP
            for c in activated
        ),
        "guard_worsened": sum(
            c["errors_pp"]["guard"] > c["errors_pp"]["drift"] + EPSILON_PP
            for c in activated
        ),
        "city_choice_counts": dict(Counter(c["choice"] for c in cells)),
        "city_choice_eligible": sum(
            c["choice"] != "insufficient_history_flat" for c in cells
        ),
    }


def summarize(windows: list[dict]) -> dict:
    paired = [w for w in windows if w["status"] == "paired"]
    all_cells = [cell for w in paired for cell in w["cities"].values()]
    eligible = [c for c in all_cells if c["choice"] != "insufficient_history_flat"]
    return {
        "origin_counts": dict(Counter(w["status"] for w in windows)),
        "overall": _metrics(all_cells),
        "by_city": {
            city: _metrics([w["cities"][city] for w in paired]) for city in TRAIN_CITIES
        },
        "choice_eligible_only": _metrics(eligible),
        "nonoverlapping_phases": {
            f"{phase:02d}/{phase + HORIZON:02d}": _metrics(
                [
                    c
                    for w in paired
                    if (date.fromisoformat(w["origin"]).month - phase) % HORIZON == 0
                    for c in w["cities"].values()
                ]
            )
            for phase in range(1, HORIZON + 1)
        },
        "windows": windows,
    }
