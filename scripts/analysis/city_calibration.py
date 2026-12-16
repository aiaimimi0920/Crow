"""Expanding continuation-risk model. Only matured examples enter the optimizer."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from math import exp

import numpy as np

from src.analysis.six_month.contracts import TRAIN_CITIES

from .city_direction import direction

MIN_ORIGINS = 36
PENALTY = 6.0
FEATURES = (
    "last_alignment",
    "previous_alignment",
    "slowing",
    "warning",
    "season_conflict",
    "money_alignment",
    "peer_alignment",
    "strength",
)


@dataclass(frozen=True)
class Example:
    origin: date
    ready: date
    city: str
    features: tuple[float, ...]
    correct: bool


def features(
    city: str, values: dict[str, float], last: float, old: dict, flags: dict, money: int
) -> tuple[float, ...]:
    a = values[city]
    sign = direction(a)
    if not sign:
        raise ValueError("no continuation probability for flat trend")
    peers = [direction(values[k]) for k in TRAIN_CITIES if k != city]
    return (
        sign * direction(last - 100),
        sign * direction(old["previous_three_pct"]),
        int(old["slowing"]),
        int(flags["warning"] is not None),
        int(flags["season_conflict"]),
        sign * money,
        sign * sum(peers) / len(peers),
        abs(a) / (1 + abs(a)),
    )


def solve(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Intercept-only pseudo-pair and L2 slopes; damped Newton on the summed loss."""
    design = np.ones((len(y) + 2, len(FEATURES) + 1))
    design[:-2, 1:] = x
    design[-2:, 1:] = 0
    target = np.append(y, [0.0, 1.0])
    reg = np.diag([0.0] + [PENALTY] * len(FEATURES))
    beta = np.zeros(design.shape[1])

    def loss(b: np.ndarray) -> float:
        z = design @ b
        return float(np.logaddexp(0, z).sum() - target @ z + (b @ reg @ b) / 2)

    for _ in range(40):
        p = np.exp(-np.logaddexp(0, -(design @ beta)))
        grad = design.T @ (p - target) + reg @ beta
        hessian = (design.T * (p * (1 - p))) @ design + reg
        step = np.linalg.solve(hessian, grad)
        if np.max(np.abs(step)) < 1e-11:
            return beta
        # Near the minimum, avoid cancellation in two almost equal losses.
        if grad @ step > 1e-10:
            before = loss(beta)
            for _ in range(16):
                if loss(beta - step) <= before - 0.25 * (grad @ step):
                    break
                step /= 2
            else:
                raise ArithmeticError("continuation line search failed")
        beta -= step
    raise ArithmeticError("continuation fit did not converge")


def fit(history: list[Example], at: date, excluded: str | None = None) -> dict:
    rows = [
        r
        for r in history
        if r.ready <= at
        and r.origin.replace(day=1) < at.replace(day=1)
        and r.city != excluded
    ]
    origins = sorted({str(r.origin)[:7] for r in rows})
    result: dict = {
        "months": len(origins),
        "rows": len(rows),
        "last_origin": origins[-1] if origins else None,
        "ready_through": max((str(r.ready) for r in rows), default=None),
        "coefficients": None,
        "constant": None,
    }
    if len(origins) >= MIN_ORIGINS:
        x = np.array([r.features for r in rows])
        y = np.array([r.correct for r in rows], dtype=float)
        result.update(
            coefficients=solve(x, y).tolist(),
            constant=float((y.sum() + 1) / (len(rows) + 2)),
        )
    return result


def probability(model: dict, x: tuple[float, ...] | None) -> float | None:
    b = model["coefficients"]
    if x is None or b is None:
        return None
    return 1 / (1 + exp(-float(np.dot(b, (1.0, *x)))))


def adjust(a: float, p: float | None) -> float:
    return -a / 2 if p is not None and p < 0.5 else a


def forecast(at: date, history: list[Example], inputs: dict) -> dict:
    model = fit(history, at)
    others = {k: fit(history, at, k) for k in TRAIN_CITIES}
    cities = {}
    for city, c in inputs.items():
        a = c["initial"]
        x = c["features"]
        p = probability(model, x)
        other = probability(others[city], x)
        estimates = {
            "initial": a,
            "pivot": c["pivot"],
            "candidate": adjust(a, p),
            "transfer": adjust(a, other),
        }
        cities[city] = {
            "features": x,
            "forecast_pct": estimates,
            "forecast_sign": {k: direction(v) for k, v in estimates.items()},
            "p": p,
            "constant": model["constant"] if x is not None else None,
            "other_p": other,
            "other_constant": others[city]["constant"] if x is not None else None,
        }
    return {"model": model, "other_models": others, "cities": cities}
