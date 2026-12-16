"""Within-month rank learning and quota control, using reference labels only."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from math import prod

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_rolling import EPSILON_PP


def trailing(cal: Calendar, m: date, at: date, city: str) -> tuple[int, ...]:
    ticks = []
    for lag in range(12):
        published, values = cal[add_months(m, -lag)]
        if published > at:
            raise ValueError("unpublished rank input")
        v = values[city] * 10
        if v != round(v) or v <= 0:
            raise ValueError("invalid index")
        ticks.append(round(v))
    return tuple(prod(ticks[:n]) for n in (1, 3, 6, 12))


def relative(values: tuple[int, ...], basket: list[tuple[int, ...]]) -> list[float]:
    return [
        sum((v > b[j]) - (v < b[j]) for b in basket) / len(basket)
        for j, v in enumerate(values)
    ]


@dataclass(frozen=True)
class Fit:
    train_end: date
    ready: date
    n: int
    weights: list[float]


def roll(ref: Calendar, stage: str) -> dict[date, Fit]:
    """Fit for m only after the outcome ending in m-1 has been published."""
    shift = {"initial": 2, "revision": 1}[stage]
    start = add_months(min(ref), 11)
    lhs = np.eye(4) * 12
    rhs = np.zeros(4)
    fits = {}
    n = 0
    for m in sorted(ref):
        end = add_months(m, -1)
        source = add_months(end, -6 - shift)
        if source < start:
            continue
        origin = add_months(source, shift)
        at = origin.replace(day=12) if shift == 2 else ref[source][0]
        if at.replace(day=1) != origin or ref[source][0] > at:
            raise ValueError("invalid historical issue date")
        basket = [trailing(ref, source, at, k) for k in BASKET]
        features = np.array([relative(v, basket) for v in basket])
        labels = [add_months(origin, i) for i in range(1, 7)]
        ready = max(ref[i][0] for i in labels)
        if ready >= ref[m][0] or labels[-1] != end:
            raise ValueError("unavailable training label")
        truth = np.array(
            [
                direction(prod(round(ref[i][1][k] * 10) for i in labels) - 1000**6)
                for k in BASKET
            ]
        )
        lhs += features.T @ features / len(BASKET)
        rhs += features.T @ (truth - truth.mean()) / len(BASKET)
        n += 1
        if n >= 36:
            fits[m] = Fit(end, ready, n, np.linalg.solve(lhs, rhs).tolist())
    return fits


def quota(base: dict[str, int], values: dict[str, float]) -> dict[str, int]:
    active = [k for k, s in base.items() if s]
    count = sum(base[k] > 0 for k in active)
    if not count or count == len(active):
        return base.copy()
    cutoff = sorted((values[k] for k in active), reverse=True)[count - 1]
    high = {k for k in active if values[k] > cutoff + EPSILON_PP}
    tied = {k for k in active if abs(values[k] - cutoff) <= EPSILON_PP}
    keep = {k for k in tied if base[k] > 0}
    left = count - len(high)
    if left == len(tied):
        high.update(tied)
    elif left == len(keep):
        high.update(keep)
    else:
        return base.copy()
    return {k: 0 if not s else 1 if k in high else -1 for k, s in base.items()}


def project(cal: Calendar, ref: Calendar, w: dict, fits: dict[date, Fit]) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    at = date.fromisoformat(w["issued_on"])
    fit = fits.get(m)
    base = {k: c["forecast_sign"]["Z"] for k, c in w["cities"].items()}
    sides = {p: base.copy() for p in "BMNX"}
    scores: dict[str, dict] = {k: {} for k in base}
    audit = None
    if fit is not None:
        if fit.ready > at or fit.train_end >= m:
            raise ValueError("training clock violation")
        basket = [trailing(ref, m, at, k) for k in BASKET]
        market = sum(direction(x[2] - 1000**6) for x in basket) / len(basket)
        audit = {
            "n": fit.n,
            "end": str(fit.train_end),
            "ready": str(fit.ready),
            "weights": fit.weights,
            "market": market,
        }
        for k, side in base.items():
            x = relative(trailing(cal, m, at, k), basket)
            score = sum(a * b for a, b in zip(x, fit.weights, strict=True))
            scores[k] = {"B": score, "M": sum(x) / 4, "N": x[0]}
            if side:
                sides["X"][k] = direction(score + market) or side
        for p in "BMN":
            sides[p] = quota(base, {k: v[p] for k, v in scores.items()})
    cells = {}
    for k, c in w["cities"].items():
        pct = {p: c["forecast_pct"][p] for p in "UQTDZ"}
        z = pct["Z"]
        for p, v in sides.items():
            pct[p] = z if v[k] == base[k] else -z / 2
        cells[k] = {
            "ranks": scores[k],
            "forecast_pct": pct,
            "forecast_sign": {p: direction(v) for p, v in pct.items()},
        }
    for p in "BMN":
        if sum(c["forecast_sign"][p] > 0 for c in cells.values()) != sum(
            v > 0 for v in base.values()
        ):
            raise ValueError("changed monthly quota")
    return {**{k: w[k] for k in DATES}, "fit": audit, "cities": cells}
