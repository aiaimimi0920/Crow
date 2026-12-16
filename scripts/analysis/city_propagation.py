"""Fit two constrained monthly recursions on the observable group history only."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from math import expm1, isclose

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_rolling import EPSILON_PP
from .city_size_vote import change
from .city_transfer import Groups
from .city_triage import GAPS, select, signal

MIN_TARGETS = 36


def constrained(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Least squares over the triangle with vertices (0,0), (1,0), (0,1)."""
    free = np.linalg.lstsq(x, y, rcond=None)[0]
    if free.min() >= 0 and free.sum() <= 1:
        return free
    candidates = []
    for base, step in (
        (np.zeros(2), np.array([1.0, 0.0])),
        (np.zeros(2), np.array([0.0, 1.0])),
        (np.array([0.0, 1.0]), np.array([1.0, -1.0])),
    ):
        v = x @ step
        scale = v @ v
        # A constant objective along an edge admits a minimum-norm solution.
        t = v @ (y - x @ base) / scale if scale else -(base @ step) / (step @ step)
        candidates.append(base + np.clip(t, 0, 1) * step)
    return min(candidates, key=lambda w: (np.sum((x @ w - y) ** 2), w @ w))


def propagate(z: np.ndarray, steps: int) -> tuple[np.ndarray, np.ndarray]:
    # Row t predicts row t+1 from three preceding observations; pool by month.
    recent = z[2:-1].ravel()
    prior = ((z[:-3] + z[1:-2]) / 2).ravel()
    w = constrained(np.column_stack([recent, prior]), z[3:].ravel())
    seq = list(z[-3:])
    for _ in range(steps):
        seq.append(w[0] * seq[-1] + w[1] * (seq[-2] + seq[-3]) / 2)
    return w, np.stack(seq[3:])


def tick(pct: float) -> float:
    return float(Decimal(str(pct)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def estimate(
    history: np.ndarray, bridge: int
) -> tuple[dict, list[tuple[float, float]]]:
    if (
        history.shape[1] != 4
        or len(history) < MIN_TARGETS + 3
        or bridge not in (1, 2)
        or not np.isfinite(history).all()
        or history.min() <= 0
    ):
        raise ValueError("invalid observed group window")
    x = 100 * np.log(history / 100)
    mean = x.mean(axis=1, keepdims=True)
    a, shared = propagate(mean, bridge + 6)
    b, local = propagate(x - mean, bridge + 6)
    path = shared + local
    predictions = [
        (tick(100 * expm1(seq[0] / 100)), 100 * expm1(sum(seq[bridge:]) / 100))
        for seq in path.T
    ]
    return {"shared": a.tolist(), "local": b.tolist()}, predictions


def apply(u: float, warning: bool | None, step: float, direct: float) -> float:
    if (
        select(u, warning) in ("small", "alert")
        and direction(u) * direction(step) < 0
        and direction(u) * direction(direct) < 0
    ):
        return direct
    return u


def project(
    cal: Calendar, groups: Groups, stage: str, prior: dict, *, bounds: bool
) -> dict | None:
    at = date.fromisoformat(prior["issued_on"])
    origin = date.fromisoformat(prior["origin"])
    bridge = {"initial": 2, "revision": 1}[stage]
    last = add_months(origin.replace(day=1), -bridge)
    months = sorted(m for m, (available, _) in cal.items() if available <= at)
    if not months:
        return None
    cities = {k for group in groups.values() for k in group}
    if (
        months[-1] != last
        or len(months) < 3
        or months[0] != min(cal)
        or any(m != add_months(months[0], i) for i, m in enumerate(months))
        or prior["last_observation"] != str(last)[:7]
        or origin.day != 12
        or at.replace(day=1) != origin.replace(day=1)
        or (at != origin if bridge == 2 else at <= origin or cal[last][0] != at)
        or prior["cities"].keys() != cities
    ):
        raise ValueError("unaligned propagation inputs")
    targets = len(months) - 3
    fits = {}
    predictions: dict[str, tuple[float, float]] = {}
    for name, group in groups.items():
        if targets >= MIN_TARGETS:
            history = np.array([[cal[m][1][k] for k in group] for m in months])
            fits[name], values = estimate(history, bridge)
            predictions.update(zip(group, values, strict=True))
    out = {}
    for city, c in prior["cities"].items():
        gap = city == "合肥" and (str(origin), stage) in GAPS
        u, warning = signal(c, bounds, gap)
        step, d = predictions.get(city, (None, u))
        pct = {
            "union": u,
            "candidate": u if step is None else apply(u, warning, step, d),
            "direct": d,
            "initial": change(cal, last, 3, city),
            "latest": change(cal, last, 1, city),
        }
        out[city] = {
            "forecast_pct": pct,
            "forecast_sign": {k: direction(v) for k, v in pct.items()},
            "step_pct": step,
            "warning": warning,
        }
    return {
        "origin": str(origin),
        "issued_on": str(at),
        "visible_through": str(last)[:7],
        "visible_on": str(cal[last][0]),
        "training_months": targets,
        "fits": fits,
        "cities": out,
    }


def score(cal: Calendar, call: dict, prior: dict) -> dict:
    origin = date.fromisoformat(call["origin"]).replace(day=1)
    end = add_months(origin, 6)
    step = add_months(date.fromisoformat(call["visible_through"] + "-01"), 1)
    ready = max(cal[add_months(origin, i)][0] for i in range(1, 7))
    if (
        str(ready) != prior["label_ready"]
        or str(end)[:7] != prior["target_month"]
        or not date.fromisoformat(call["issued_on"]) < cal[step][0] < ready
    ):
        raise ValueError("misaligned step or label clock")
    cells = {}
    for city, c in call["cities"].items():
        truth = prior["cities"][city]["observed_pct"]
        if not isclose(truth, change(cal, end, 6, city), abs_tol=EPSILON_PP, rel_tol=0):
            raise ValueError("different six-month label")
        cells[city] = {
            **c,
            "observed_pct": truth,
            "observed_sign": direction(truth),
            "observed_step_pct": change(cal, step, 1, city),
        }
    return {
        **call,
        "target_month": str(end)[:7],
        "label_ready": str(ready),
        "step_ready": str(cal[step][0]),
        "cities": cells,
    }
