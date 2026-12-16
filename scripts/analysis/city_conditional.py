"""Estimate absolute direction by marginalizing an unobserved market scenario."""

from __future__ import annotations

from datetime import date
from math import tanh
from statistics import median

import numpy as np

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_relative import GAP, MIN_MONTHS
from .city_spread import SCALE, centered, returns


def features(cal: Calendar, m: date, at: date, cities: tuple[str, ...]) -> np.ndarray:
    """One row per city. Last column is not transformed until after aggregation."""
    for lag in range(6):
        day, row = cal[add_months(m, -lag)]
        if day > at or row.keys() != set(cities):
            raise ValueError("unpublished feature or changed cities")
    signs = np.sign(
        [[cal[add_months(m, -i)][1][k] - 100 for i in range(6)] for k in cities]
    )
    pct = returns(cal, m, at, 3, cities)
    return np.column_stack(
        (
            signs[:, 0],
            signs[:, 1:3].mean(1),
            signs[:, 3:].mean(1),
            [pct[k] / SCALE for k in cities],
        )
    )


def aggregate(rows: np.ndarray) -> np.ndarray:
    return np.array([*rows[:, :3].mean(0), tanh(median(rows[:, 3]))])


def local(rows: np.ndarray) -> np.ndarray:
    return np.column_stack((rows[:, :3], np.tanh(rows[:, 3])))


def sample(ref: Calendar, month: date, issue: date, end: date, at: date) -> np.ndarray:
    raw = features(ref, month, issue, BASKET)
    x = np.stack([aggregate(np.delete(raw, i, axis=0)) for i in range(len(BASKET))])
    payoff = returns(ref, end, at, 6, BASKET)
    delta = centered(payoff)
    market = [direction((payoff[k] - delta[k]) / SCALE) for k in BASKET]
    actual = [direction(payoff[k] / SCALE) for k in BASKET]
    return np.column_stack((x, local(raw), market, actual))


def logistic(x: np.ndarray, side: np.ndarray) -> list[float]:
    """Newton steps on month-averaged log loss plus half the squared norm."""
    y = (side + 1) / 2
    beta = np.zeros(x.shape[1])
    eye = np.eye(len(beta))
    unit = len(BASKET)
    for _ in range(40):
        logits = x @ beta
        p = np.exp(-np.logaddexp(0, -logits))
        grad = x.T @ (p - y) + unit * beta
        hessian = (x.T * (p * (1 - p))) @ x + unit * eye
        step = np.linalg.solve(hessian, grad)
        if np.max(np.abs(step)) < 1e-11:
            return beta.tolist()
        # The third derivative is bounded relative to curvature along the step.
        bound = float(np.max(np.abs(x @ step)))
        beta -= step * (np.log1p(bound) / bound if bound > 1e-6 else 1)
    raise ArithmeticError("conditional logistic fit failed to converge")


def fit(months: list[np.ndarray]) -> dict:
    rows = np.vstack(months)
    x, z, market, y = rows[:, :4], rows[:, 4:8], rows[:, 8], rows[:, 9]
    return {
        "P": logistic(x, market),
        "C": logistic(np.column_stack((market, z - x)), y),
        "D": logistic(np.column_stack((x, z - x)), y),
        "L": logistic(z, y),
    }


class Training:
    def __init__(self, ref: Calendar, stage: str):
        self.ref, self.gap = ref, GAP[stage]
        self.next = add_months(min(ref), 5)
        self.last = date.min
        self.audit: list[dict] = []
        self.samples: list[np.ndarray] = []

    def advance(self, m: date, at: date) -> dict | None:
        if at <= self.last or add_months(at.replace(day=1), -self.gap) != m:
            raise ValueError("invalid conditional clock")
        self.last = at
        while add_months(self.next, self.gap + 6) < m:
            origin = add_months(self.next, self.gap)
            end = add_months(origin, 6)
            issue = origin.replace(day=12) if self.gap == 2 else self.ref[self.next][0]
            ready = max(self.ref[add_months(end, -i)][0] for i in range(6))
            if issue.replace(day=1) != origin or not issue < ready <= at:
                raise ValueError("misaligned issue or immature returns")
            self.samples.append(sample(self.ref, self.next, issue, end, at))
            self.audit.append(
                {
                    "origin": str(origin)[:7],
                    "issued_on": str(issue),
                    "target_month": str(end)[:7],
                    "label_ready": str(ready),
                }
            )
            self.next = add_months(self.next, 1)
        if len(self.samples) < MIN_MONTHS:
            return None
        x = aggregate(features(self.ref, m, at, BASKET))
        return {"market": x.tolist(), "coefficients": fit(self.samples)}


def estimate(model: dict, z: np.ndarray) -> dict[str, float]:
    x = np.array(model["market"])
    d = z - x

    def p(k: str, v: np.ndarray) -> float:
        return float(np.exp(-np.logaddexp(0, -(v @ model["coefficients"][k]))))

    market = p("P", x)
    up, down = (p("C", np.r_[s, d]) for s in (1, -1))
    return {
        "P": market,
        "D": p("D", np.r_[x, d]),
        "L": p("L", z),
        "up": up,
        "down": down,
        "flat": p("C", np.r_[0, d]),
        "H": market * up + (1 - market) * down,
    }


def decide(old: dict, probs: dict[str, float] | None) -> dict:
    pct = {k: old[k] for k in "UFAQ"}
    q = pct["Q"]
    flips = dict.fromkeys("BTSMN", False)
    if probs:
        h, d, p, l = (direction(probs[k] - 0.5) * direction(q) < 0 for k in "HDPL")
        flips = {"B": h and d, "T": h, "S": d, "M": p, "N": l}
    pct.update({k: -q / 2 if flip else q for k, flip in flips.items()})
    return {
        "probabilities": probs,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(cal: Calendar, train: Training, w: dict) -> dict:
    at = date.fromisoformat(w["issued_on"])
    origin = date.fromisoformat(w["origin"])
    first = origin.replace(day=1)
    m = add_months(first, -train.gap)
    cities = tuple(w["cities"])
    if (
        origin.day != 12
        or not origin <= at < add_months(first, 1)
        or (train.gap == 2) != (at == origin)
        or str(m)[:7] != w["reference_month"]
        or str(add_months(first, 6))[:7] != w["target_month"]
        or cal[m][0] > at
        or (train.gap == 1 and cal[m][0] != at)
        or set(cities) != cal[m][1].keys()
        or set(cities).intersection((*BASKET, *HOLDOUT_CITIES))
    ):
        raise ValueError("misaligned clock or reserved city")
    model = train.advance(m, at)
    data = local(features(cal, m, at, cities)) if model else None
    cells = {}
    for i, k in enumerate(cities):
        probs = estimate(model, data[i]) if data is not None and model else None
        cells[k] = decide(w["cities"][k]["forecast_pct"], probs)
    return {
        **{k: w[k] for k in DATES},
        "months": len(train.audit),
        "fit": model,
        "cities": cells,
    }
