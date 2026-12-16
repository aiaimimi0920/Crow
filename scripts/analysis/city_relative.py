"""Fit only within-month differences in the 16 reference cities, never target labels."""

from __future__ import annotations

from datetime import date

import numpy as np

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET, votes
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_size_vote import change
from .city_turn_gate import score

LAGS = ((0, 1), (1, 3), (3, 6), (6, 12))
GAP = {"initial": 2, "revision": 1}
MIN_MONTHS = 36
PENALTY = 12


def signals(cal: Calendar, end: date, at: date, cities: tuple[str, ...]) -> np.ndarray:
    signs = []
    for i in range(12):
        day, prices = cal[add_months(end, -i)]
        if day > at or prices.keys() != set(cities):
            raise ValueError("unavailable price or changed panel")
        signs.append([direction(prices[k] - 100) for k in cities])
    return np.stack([np.mean(signs[a:b], axis=0) for a, b in LAGS], axis=1)


class Donors:
    """Release consecutive training months only after the full target is public."""

    def __init__(self, cal: Calendar, stage: str):
        self.cal = cal
        self.gap = GAP[stage]
        self.next_end = add_months(min(cal), 11)
        self.gram = PENALTY * np.eye(len(LAGS))
        self.rhs = np.zeros(len(LAGS))
        self.months = 0
        self.through: date | None = None
        self.ready: date | None = None
        self.previous = date.min

    def advance(self, last: date, at: date) -> dict | None:
        if at <= self.previous or last != add_months(at.replace(day=1), -self.gap):
            raise ValueError("nonmonotone or mismatched forecast clock")
        self.previous = at
        while add_months(self.next_end, self.gap + 6) <= last:
            end = self.next_end
            origin = add_months(end, self.gap)
            target = add_months(origin, 6)
            ready = max(self.cal[add_months(target, -i)][0] for i in range(6))
            if ready > at:
                raise ValueError("unreleased donor outcome")
            issued = origin.replace(day=12) if self.gap == 2 else self.cal[end][0]
            if issued.replace(day=1) != origin or issued >= ready:
                raise ValueError("misdated donor origin")
            x = signals(self.cal, end, issued, BASKET)
            y = np.array([direction(change(self.cal, target, 6, k)) for k in BASKET])
            x -= x.mean(axis=0)
            self.gram += x.T @ x / len(BASKET)
            self.rhs += x.T @ (y - y.mean()) / len(BASKET)
            self.months += 1
            self.through = origin
            self.ready = ready
            self.next_end = add_months(end, 1)
        if self.months < MIN_MONTHS:
            return None
        center = signals(self.cal, last, at, BASKET).mean(axis=0)
        return {
            "months": self.months,
            "through": str(self.through)[:7],
            "label_ready": str(self.ready),
            "weights": np.linalg.solve(self.gram, self.rhs).tolist(),
            "center": center.tolist(),
        }


def decide(prior: dict, fit: dict | None, x: np.ndarray | None) -> dict:
    u = prior["forecast_pct"]["union"]
    pct = {"U": u, "F": prior["forecast_pct"]["candidate"], "H": u, "S": u}
    relative = None
    if fit is not None:
        if x is None:
            raise ValueError("missing target features")
        common = fit["center"][0]
        relative = float((x - fit["center"]) @ fit["weights"])
        if prior["high_risk"] and direction(u):
            for key, value in (("H", common + relative), ("S", common)):
                if direction(value) * direction(u) < 0:
                    pct[key] = -u / 2
    return {
        "forecast_pct": pct,
        "forecast_sign": {key: direction(v) for key, v in pct.items()},
        "high_risk": prior["high_risk"],
        "features": x.tolist() if x is not None else None,
        "relative": relative,
    }


def project(
    prices: Calendar,
    donors: Donors,
    cities: tuple[str, ...],
    w: dict,
) -> dict:
    if set(cities).intersection((*BASKET, *HOLDOUT_CITIES)):
        raise ValueError("target overlaps reference or frozen split")
    at = date.fromisoformat(w["issued_on"])
    origin = date.fromisoformat(w["origin"])
    base = origin.replace(day=1)
    last = add_months(base, -donors.gap)
    if (
        origin.day != 12
        or at.replace(day=1) != base
        or (at != origin if donors.gap == 2 else at <= origin or at != prices[last][0])
        or w["target_month"] != str(add_months(base, 6))[:7]
        or w["reference_month"] != str(last)[:7]
        or last != max(m for m, (available, _) in prices.items() if available <= at)
        or w["cities"].keys() != set(cities)
        or votes(donors.cal, last, at) != w["basket"]
        or (last in donors.cal and w["basket"] is None)
    ):
        raise ValueError("inconsistent decision calendar, basket or target cities")
    fit = donors.advance(last, at)
    x = signals(prices, last, at, cities) if fit else None
    return {
        **{k: w[k] for k in ("origin", "issued_on", "reference_month", "target_month")},
        "fit": fit,
        "cities": {
            city: decide(w["cities"][city], fit, x[i] if x is not None else None)
            for i, city in enumerate(cities)
        },
    }


def replay(
    prices: Calendar,
    ref: Calendar,
    cities: tuple[str, ...],
    stage: str,
    prior: list[dict],
) -> list[dict]:
    donors = Donors(ref, stage)
    calls = [project(prices, donors, cities, w) for w in prior]
    return [score(prices, c, w) for c, w in zip(calls, prior, strict=True)]
