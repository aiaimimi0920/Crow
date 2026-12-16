"""Find similar local and market paths among matured, non-overlapping donor months."""

from __future__ import annotations

from datetime import date

import numpy as np

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_relative import GAP, LAGS
from .city_size_vote import change

CITIES = tuple(sorted(BASKET))


def paths(cal: Calendar, end: date, at: date, cities: tuple[str, ...]) -> np.ndarray:
    """Integers in 1/96 of 0.1 pp allow exact means over 1, 2, 3, 6 months and 16 cities."""
    values = []
    for i in range(12):
        day, prices = cal[add_months(end, -i)]
        if day > at or prices.keys() != set(cities):
            raise ValueError("unavailable price path or changed cities")
        values.append([round(prices[k] * 10) - 1000 for k in cities])
    return np.stack(
        [np.sum(values[a:b], axis=0) * (96 // (b - a)) for a, b in LAGS], axis=1
    )


def pick(cost: np.ndarray, step: int = 6) -> list[int]:
    """Months are consecutive, oldest first; tie-break before removing neighbours."""
    chosen: list[int] = []
    for idx in np.argsort(cost, kind="stable").tolist():
        if all(abs(idx - other) >= step for other in chosen):
            chosen.append(idx)
            if len(chosen) == 6:
                break
    return chosen


def match(local: np.ndarray, market: np.ndarray, archive: list[dict]) -> dict:
    city = local.argmin(axis=1)
    best = local.min(axis=1)

    def select(cost: np.ndarray, step: int = 6, aggregate: bool = False) -> list[dict]:
        out = []
        for i in pick(cost, step):
            row = archive[i]
            name = CITIES[city[i]] if not aggregate else "market"
            out.append(
                {
                    "origin": row["origin"],
                    "city": name,
                    "distance": int(cost[i]),
                    "side": row["labels"][name],
                }
            )
        return out

    return {
        "B": select(best + market),
        "T": select(best),
        "S": select(market, aggregate=True),
        "M": select(best + market, 1),
    }


def decide(old: dict, selected: dict) -> dict:
    pct = {k: old[k] for k in "UFAQ"}
    q = pct["Q"]
    for k in "BTSMN":
        choices = selected.get("B" if k == "N" else k, [])
        opposed = sum(h["side"] * direction(q) < 0 for h in choices)
        flip = len(choices) == 6 and opposed >= (4 if k == "N" else 5)
        pct[k] = -q / 2 if flip else q
    return {
        "matches": selected,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


class Walk:
    def __init__(self, cal: Calendar, ref: Calendar, stage: str):
        self.cal, self.ref = cal, ref
        self.gap = GAP[stage]
        self.cities = tuple(cal[min(cal)][1])
        if not self.cities or set(self.cities).intersection((*CITIES, *HOLDOUT_CITIES)):
            raise ValueError("reserved or overlapping city")
        self.next = add_months(min(ref), 11)
        self.previous = date.min
        self.history: list[np.ndarray] = []
        self.archive: list[dict] = []

    def advance(self, m: date, at: date) -> None:
        if at <= self.previous or add_months(at.replace(day=1), -self.gap) != m:
            raise ValueError("inconsistent path clock")
        self.previous = at
        while add_months(self.next, self.gap + 6) < m:
            h = self.next
            origin = add_months(h, self.gap)
            end = add_months(origin, 6)
            issue = origin.replace(day=12) if self.gap == 2 else self.ref[h][0]
            ready = max(self.ref[add_months(end, -i)][0] for i in range(6))
            if issue.replace(day=1) != origin or not issue < ready <= at:
                raise ValueError("unreleased history or mismatched historical issue")
            x = paths(self.ref, h, issue, CITIES)
            labels = {k: direction(change(self.ref, end, 6, k)) for k in CITIES}
            labels["market"] = direction(sum(labels.values()))
            self.archive.append(
                {
                    "origin": str(origin)[:7],
                    "issued_on": str(issue),
                    "target_month": str(end)[:7],
                    "label_ready": str(ready),
                    "labels": labels,
                }
            )
            self.history.append(x)
            self.next = add_months(h, 1)

    def project(self, w: dict) -> dict:
        origin = date.fromisoformat(w["origin"])
        at = date.fromisoformat(w["issued_on"])
        first = origin.replace(day=1)
        m = add_months(first, -self.gap)
        if (
            origin.day != 12
            or not origin <= at < add_months(first, 1)
            or (self.gap == 2) != (at == origin)
            or w["reference_month"] != str(m)[:7]
            or w["target_month"] != str(add_months(first, 6))[:7]
            or self.cal[m][0] > at
            or (self.gap == 1 and self.cal[m][0] != at)
            or w["cities"].keys() != set(self.cities)
        ):
            raise ValueError("changed calendar or panel")
        self.advance(m, at)
        selected: dict[str, dict] = {}
        if len(self.history) >= 6:
            arr = np.stack(self.history)
            center = paths(self.ref, m, at, CITIES).sum(axis=0) // len(CITIES)
            market = np.abs(arr.sum(axis=1) // len(CITIES) - center).sum(axis=1)
            xs = paths(self.cal, m, at, self.cities)
            for k, x in zip(self.cities, xs, strict=True):
                selected[k] = match(np.abs(arr - x).sum(axis=2), market, self.archive)
        return {
            **{k: w[k] for k in DATES},
            "history_months": len(self.history),
            "cities": {
                k: decide(c["forecast_pct"], selected.get(k, {}))
                for k, c in w["cities"].items()
            },
        }
