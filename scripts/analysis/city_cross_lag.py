"""Fit two directions of cross-market prediction using released donor outcomes only."""

from __future__ import annotations

from datetime import date

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_relative import GAP, LAGS, MIN_MONTHS, PENALTY
from .city_size_vote import change
from .city_turn_gate import score
from .city_two_markets_source import UNIVERSE

MARKETS = ("resale", "new")
TASKS = ("next", "half")


def features(cal: Calendar, m: date, at: date, cities: tuple[str, ...]) -> np.ndarray:
    data = []
    for i in range(12):
        day, prices = cal[add_months(m, -i)]
        if day > at:
            raise ValueError("unpublished feature month")
        data.append([direction(prices[k] - 100) for k in cities])
    return np.column_stack([np.mean(data[a:b], axis=0) for a, b in LAGS])


def outcomes(cal: Calendar, end: date, n: int, cities: tuple[str, ...]) -> np.ndarray:
    return np.array([direction(change(cal, end, n, k)) for k in cities])


class Rolling:
    """Update the shared Gram matrix once per month, not once per target city."""

    def __init__(self, ref: Calendar, new: Calendar, stage: str, task: str):
        if task not in TASKS or min(ref) != min(new):
            raise ValueError("unexpected task or donor history")
        self.data = (ref, new)
        self.gap = GAP[stage]
        self.span = 1 if task == "next" else 6
        self.offset = 1 if task == "next" else self.gap + 6
        self.cursor = add_months(min(ref), 11)
        self.gram = PENALTY * np.eye(8)
        self.rhs = np.zeros((8, 2))
        self.months = 0
        self.through: date | None = None
        self.ready: date | None = None
        self.previous = date.min

    def advance(self, m: date, at: date) -> dict | None:
        if at <= self.previous or m != add_months(at.replace(day=1), -self.gap):
            raise ValueError("nonmonotone or mismatched schedule")
        self.previous = at
        while (end := add_months(self.cursor, self.offset)) < m:
            origin = add_months(self.cursor, self.gap)
            issued = (
                origin.replace(day=12)
                if self.gap == 2
                else self.data[0][self.cursor][0]
            )
            releases = [
                cal[add_months(end, -i)][0]
                for cal in self.data
                for i in range(self.span)
            ]
            ready = max(releases)
            # On the 12th, next month's index is published later in the same issue month.
            if issued.replace(day=1) != origin or min(releases) <= issued or ready > at:
                raise ValueError("unavailable historical label")
            x = np.column_stack(
                [features(cal, self.cursor, issued, BASKET) for cal in self.data]
            )
            y = np.column_stack(
                [outcomes(cal, end, self.span, BASKET) for cal in self.data]
            )
            x -= x.mean(axis=0)
            self.gram += x.T @ x / len(BASKET)
            self.rhs += x.T @ (y - y.mean(axis=0)) / len(BASKET)
            self.months += 1
            self.through, self.ready = end, ready
            self.cursor = add_months(self.cursor, 1)
        if self.months < MIN_MONTHS:
            return None
        solo = np.zeros_like(self.rhs)
        for i in range(2):
            cols = slice(i * 4, i * 4 + 4)
            solo[cols, i] = np.linalg.solve(self.gram[cols, cols], self.rhs[cols, i])
        return {
            "months": self.months,
            "last_target": str(self.through)[:7],
            "ready_on": str(self.ready),
            "H": solo.tolist(),
            "D": np.linalg.solve(self.gram, self.rhs).tolist(),
        }


def schedule(
    ref: Calendar, new: Calendar, stage: str, windows: list[dict]
) -> list[dict]:
    models = {k: Rolling(ref, new, stage, k) for k in TASKS}
    out = []
    for w in windows:
        m = date.fromisoformat(w["reference_month"] + "-01")
        at = date.fromisoformat(w["issued_on"])
        origin = at.replace(day=12)
        if (
            w["origin"] != str(origin)
            or w["target_month"] != str(add_months(origin, 6))[:7]
            or (stage == "initial" and at.day != 12)
            or (
                stage == "revision" and (at <= origin or (m in ref and ref[m][0] != at))
            )
        ):
            raise ValueError("misdated forecast")
        fits = {k: model.advance(m, at) for k, model in models.items()}
        state = None
        if all(fits.values()):
            center = np.column_stack(
                [features(cal, m, at, BASKET) for cal in (ref, new)]
            ).mean(axis=0)
            state = {"center": center.tolist(), "fits": fits}
        out.append({**{k: w[k] for k in DATES}, "state": state})
    return out


def project(prices: Calendar, new: Calendar, w: dict, prior: dict, model: dict) -> dict:
    cities = tuple(w["cities"])
    if (
        not set(cities) <= set(UNIVERSE).difference(BASKET)
        or w["cities"].keys() != prior["cities"].keys()
        or any(w[k] != model[k] or w[k] != prior[k] for k in DATES)
    ):
        raise ValueError("unaligned city, issue or model")
    state = model["state"]
    estimates = {}
    if state:
        m = date.fromisoformat(w["reference_month"] + "-01")
        at = date.fromisoformat(w["issued_on"])
        x = (
            np.column_stack([features(cal, m, at, cities) for cal in (prices, new)])
            - state["center"]
        )
        estimates = {
            task: {key: x @ np.array(fit[key]) for key in "HD"}
            for task, fit in state["fits"].items()
        }
    cells = {}
    for i, k in enumerate(cities):
        c = prior["cities"][k]
        pct = {j: w["cities"][k]["forecast_pct"][j] for j in "UFAQ"}
        u = pct["U"]
        if any(c["forecast_pct"][j] != pct[j] for j in "UFA"):
            raise ValueError("changed reference direction")
        forecasts = {
            task: {j: pred[j][i].tolist() for j in "HD"}
            for task, pred in estimates.items()
        }
        for j in "HD":
            pct[j] = pct["Q"]
            if state and c["high_risk"]:
                if pct["Q"] != pct["A"]:
                    raise ValueError("overlapping eligibility")
                opinion = state["center"][0] + forecasts["half"][j][0]
                pct[j] = -u / 2 if direction(u) * direction(opinion) < 0 else u
        cells[k] = {
            "relative": forecasts,
            "forecast_pct": pct,
            "forecast_sign": {j: direction(v) for j, v in pct.items()},
        }
    return {**{k: w[k] for k in DATES}, "cities": cells}


def mark(prices: Calendar, ref: Calendar, new: Calendar, call: dict, old: dict) -> dict:
    row = score(prices, call, old)
    cities = tuple(row["cities"])
    if not row["cities"][cities[0]]["relative"]:
        return row
    m = date.fromisoformat(row["reference_month"] + "-01")
    target = date.fromisoformat(row["target_month"] + "-01")
    for task, end, n in (("next", add_months(m, 1), 1), ("half", target, 6)):
        if any(
            str(c[add_months(end, -i)][0]) <= row["issued_on"]
            for c in (prices, ref, new)
            for i in range(n)
        ):
            raise ValueError("target already public at issue")
        y = np.column_stack(
            [
                outcomes(local, end, n, cities)
                - outcomes(donors, end, n, BASKET).mean()
                for local, donors in ((prices, ref), (new, new))
            ]
        )
        for i, k in enumerate(cities):
            row["cities"][k]["relative"][task]["truth"] = y[i].tolist()
    return row
