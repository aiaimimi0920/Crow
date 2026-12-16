"""Allocate a fixed six-month log change; score cumulative paths, not new endpoints."""

from __future__ import annotations

from collections import Counter
from math import fsum, isclose
from statistics import mean

from src.analysis.six_month.contracts import TRAIN_CITIES

from .city_decay import pct
from .city_market import LOOKBACK
from .city_regime import STATES
from .city_rolling import EPSILON_PP, HORIZON

METHODS = ("half_guard", "joint_shape", "front_all", "normalized_decay")
VOTES = {"continue": 0.75, "slow": 0.25, "uncertain": 0.5}
AGE_CUTOFF = 4


def allocate(drift: float, state: str, lag: int) -> dict[str, list[float]]:
    """Only origin-time quantities enter this calculation."""
    if lag not in (1, 2) or state not in STATES:
        raise ValueError("unexpected lag or trend state")
    k = AGE_CUTOFF - lag
    if state in ("flat", "reverse"):
        return {m: [0.0] * HORIZON for m in METHODS}

    def split(w: float) -> list[float]:
        tail = (HORIZON / 2 - k * w) / (HORIZON - k)
        return [drift * w] * k + [drift * tail] * (HORIZON - k)

    # The common age factor cancels when the weights are normalized.
    decay = [2 ** (-j / LOOKBACK) for j in range(1, HORIZON + 1)]
    scale = drift / (2 * mean(decay))
    return {
        "half_guard": [drift / 2] * HORIZON,
        "joint_shape": split(VOTES[state]),
        "front_all": split(0.75),
        "normalized_decay": [scale * v for v in decay],
    }


def cumulative(moves: list[float]) -> list[float]:
    return [pct(moves[:j]) for j in range(1, HORIZON + 1)]


def _check(actual: float, expected: float) -> None:
    if not isclose(actual, expected, abs_tol=EPSILON_PP, rel_tol=0):
        raise ValueError("inconsistent frozen path or endpoint")


def _cell(c: dict, lag: int, paired: bool) -> dict:
    paths = allocate(c["median_log"], c["state"], lag)
    k = AGE_CUTOFF - lag
    if paths["half_guard"] != c["predicted_log"]["half_guard"] or (
        paths["joint_shape"][:k] != c["predicted_log"]["joint"][:k]
    ):
        raise ValueError("fixed or near-term path changed")
    endpoint = c["scenario_pct"]["half_guard"]
    curves = {key: cumulative(moves) for key, moves in paths.items()}
    for curve in curves.values():
        _check(curve[-1], endpoint)
        curve[-1] = endpoint  # Do not score floating-point roundoff as a win.
    truth = c["observed_log"]
    result = {
        "state": c["state"],
        "median_log": c["median_log"],
        "predicted_log": paths,
        "cumulative_pct": curves,
        "observed_log": truth,
        "observed_pct": c["observed_pct"],
        "loss_pp": None,
    }
    if not paired:
        if truth is not None or c["observed_pct"] is not None:
            raise ValueError("pending scenario cannot have labels")
        return result
    if truth is None or len(truth) != HORIZON:
        raise ValueError("six observed months required")
    observed = cumulative(truth)
    _check(observed[-1], c["observed_pct"])
    losses = {}
    for key, moves in paths.items():
        errors = [abs(x - y) for x, y in zip(curves[key], observed, strict=True)]
        losses[key] = {
            "path": mean(errors),
            "first_five": mean(errors[:-1]),
            "cumulative": errors,
            "single": [
                abs(pct([x]) - pct([y])) for x, y in zip(moves, truth, strict=True)
            ],
            "tail": abs(pct(moves[k:]) - pct(truth[k:])),
        }
    result["loss_pp"] = losses
    return result


def project(window: dict) -> dict:
    if window["status"] not in ("paired", "target_unavailable"):
        return dict(window)
    return {
        **window,
        "near_months": AGE_CUTOFF - window["lag"],
        "cities": {
            city: _cell(
                window["cities"][city], window["lag"], window["status"] == "paired"
            )
            for city in TRAIN_CITIES
        },
    }


def delta(c: dict, baseline: str = "half_guard") -> float:
    loss = c["loss_pp"]
    return loss["joint_shape"]["path"] - loss[baseline]["path"]


def _metrics(cells: list[dict]) -> dict:
    diffs = [delta(c) for c in cells]
    better = sum(v < -EPSILON_PP for v in diffs)
    worse = sum(v > EPSILON_PP for v in diffs)
    return {
        "n": len(cells),
        "path_mae_pp": {
            key: mean(c["loss_pp"][key]["path"] for c in cells) if cells else None
            for key in METHODS
        },
        "delta_pp": mean(diffs) if cells else None,
        "delta_vs_front_all_pp": mean(delta(c, "front_all") for c in cells)
        if cells
        else None,
        "better": better,
        "worse": worse,
        "ties": len(cells) - better - worse,
        "improvement_sum_pp": -fsum(v for v in diffs if v < -EPSILON_PP),
        "deterioration_sum_pp": fsum(v for v in diffs if v > EPSILON_PP),
    }


def _timeline(cells: list[dict]) -> dict:
    out = {}
    for key in METHODS:
        rows = [c["loss_pp"][key] for c in cells]
        out[key] = {
            **{
                metric: mean(r[metric] for r in rows) if rows else None
                for metric in ("first_five", "tail")
            },
            **{
                metric: [
                    mean(r[metric][j] for r in rows) if rows else None
                    for j in range(HORIZON)
                ]
                for metric in ("cumulative", "single")
            },
        }
    return out


def summarize(windows: list[dict]) -> dict:
    paired = [w for w in windows if w["status"] == "paired"]
    cells = [c for w in paired for c in w["cities"].values()]
    years = sorted({w["origin"][:4] for w in paired})
    return {
        "origin_counts": dict(Counter(w["status"] for w in windows)),
        "overall": _metrics(cells),
        "adjusted": _metrics([c for c in cells if c["state"] in ("continue", "slow")]),
        "timeline_mae_pp": _timeline(cells),
        "by_city": {
            city: _metrics([w["cities"][city] for w in paired]) for city in TRAIN_CITIES
        },
        "by_state": {
            s: _metrics([c for c in cells if c["state"] == s]) for s in STATES
        },
        "phases": {
            f"{i:02d}/{i + HORIZON:02d}": _metrics(
                [
                    c
                    for w in paired
                    if (int(w["origin"][5:7]) - i) % HORIZON == 0
                    for c in w["cities"].values()
                ]
            )
            for i in range(1, HORIZON + 1)
        },
        "excluding_origin_year": {
            yr: _metrics(
                [
                    c
                    for w in paired
                    if w["origin"][:4] != yr
                    for c in w["cities"].values()
                ]
            )["delta_pp"]
            for yr in years
        },
    }


def decision(reviewed: dict, earlier: dict) -> dict:
    primary = reviewed["day_12"]
    new = earlier["day_12"]

    def improved(v: float | None) -> bool:
        return v is not None and v < -EPSILON_PP

    checks = {
        "reviewed_day_12": improved(primary["overall"]["delta_pp"]),
        "reviewed_month_end": improved(reviewed["month_end"]["overall"]["delta_pp"]),
        "reviewed_three_cities": sum(
            improved(row["delta_pp"]) for row in primary["by_city"].values()
        )
        >= 3,
        "beats_front_all": improved(primary["overall"]["delta_vs_front_all_pp"]),
        "new_six_origins_and_improved": new["origin_counts"].get("paired", 0) >= 6
        and improved(new["overall"]["delta_pp"]),
    }
    return {"checks": checks, "candidate_for_further_validation": all(checks.values())}
