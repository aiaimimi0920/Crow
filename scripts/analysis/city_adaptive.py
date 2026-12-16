"""No-fit attenuation from six visible city-index changes; no price labels."""

from __future__ import annotations

from collections import Counter
from datetime import date
from math import expm1, fsum, log
from statistics import mean, median

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_candidates import ZERO_LOG, evaluate
from .city_market import LOOKBACK
from .city_rolling import EPSILON_PP, HORIZON, Bulletin

BASELINES = ("flat", "drift", "guard", "half_guard")
POLICIES = (*BASELINES, "direction_only", "stability_only", "unguarded", "adaptive")


def attenuate(moves: list[float]) -> dict:
    """Latest first. This calculation never receives a target, date or city name."""
    if len(moves) != LOOKBACK:
        raise ValueError("expected six consecutive log changes")
    d = median(moves)
    mad = median(abs(v - d) for v in moves)
    net = fsum(moves)
    gross = fsum(abs(v) for v in moves)
    direction = stability = 0.0
    if abs(d) > ZERO_LOG:
        stability = abs(d) / (abs(d) + mad)
        if abs(net) > ZERO_LOG and net * d > 0:
            direction = abs(net) / gross
    short = sum(moves[:2])
    reverse = abs(short) > ZERO_LOG and abs(d) > ZERO_LOG and short * d < 0
    weight = stability * direction
    effective = 0.0 if reverse else weight
    return {
        "median_log": d,
        "mad_log": mad,
        "direction": direction,
        "stability": stability,
        "reverse": reverse,
        "effective_weight": effective,
        "scenario_pct": {
            "direction_only": 0.0 if reverse else 100 * expm1(HORIZON * d * direction),
            "stability_only": 0.0 if reverse else 100 * expm1(HORIZON * d * stability),
            "unguarded": 100 * expm1(HORIZON * d * weight),
            "adaptive": 100 * expm1(HORIZON * d * effective),
        },
    }


def expand(records: list[Bulletin], baseline: dict) -> list[dict]:
    # The original evaluator validates the visibility clock and contiguous
    # history. Retain its exact comparators, not its city-specific fitting rule.
    windows = evaluate(records, baseline)
    index = {b.release.month: b.release.indices for b in records}
    for window in windows:
        if "cities" not in window:
            continue
        last = date.fromisoformat(window["last_observation"] + "-01")
        history = [index[add_months(last, -i)] for i in range(LOOKBACK)]
        window.pop("choice_origins")
        for city, old in window["cities"].items():
            candidate = attenuate([log(row[city] / 100) for row in history])
            if candidate["reverse"] != old["reverse"]:
                raise ValueError("reversal does not reproduce the original guard")
            estimates = candidate["scenario_pct"]
            estimates.update({k: old["scenario_pct"][k] for k in BASELINES})
            target = old["observed_pct"]
            candidate["observed_pct"] = target
            candidate["errors_pp"] = (
                None
                if target is None
                else {k: abs(estimates[k] - target) for k in POLICIES}
            )
            window["cities"][city] = candidate
    return windows


def _metrics(cells: list[dict]) -> dict:
    diffs = [c["errors_pp"]["adaptive"] - c["errors_pp"]["half_guard"] for c in cells]
    better = sum(v < -EPSILON_PP for v in diffs)
    worse = sum(v > EPSILON_PP for v in diffs)
    return {
        "n": len(cells),
        "mae_pp": {
            k: mean(c["errors_pp"][k] for c in cells) if cells else None
            for k in POLICIES
        },
        "adaptive_minus_half_guard_pp": mean(diffs) if cells else None,
        "better": better,
        "worse": worse,
        "tied": len(cells) - better - worse,
        "mean_weight": mean(c["effective_weight"] for c in cells) if cells else None,
        "zero_weight": sum(c["effective_weight"] == 0 for c in cells),
        "reversed": sum(c["reverse"] for c in cells),
        "zero_mad": sum(c["mad_log"] <= ZERO_LOG for c in cells),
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
    }


def partition(window: dict) -> str:
    if window["target_month"] <= "2021-11":
        return "earlier_only"
    if window["origin"][:7] < "2022-07":
        return "boundary"
    return "reviewed"
