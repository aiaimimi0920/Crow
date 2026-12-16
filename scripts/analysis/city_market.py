"""Observation-time city paths, with separate observed and extrapolated months."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from math import expm1, isfinite, log
from statistics import median

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

LOOKBACK = 6
MAX_RELEASE_LAG = 2


@dataclass(frozen=True)
class Release:
    month: date
    available: date
    indices: dict[str, float]
    synthetic: bool

    def __post_init__(self) -> None:
        if self.month.day != 1 or self.available < add_months(self.month, 1):
            raise ValueError("monthly index cannot precede month close")
        if set(self.indices) != set(TRAIN_CITIES) or any(
            type(v) not in (int, float) or not isfinite(v) or v <= 0
            for v in self.indices.values()
        ):
            raise ValueError("expected finite positive training-city indices")


def months_between(first: date, last: date) -> int:
    return (last.year - first.year) * 12 + last.month - first.month


@dataclass(frozen=True)
class CityPath:
    city: str
    origin: date
    last: date
    levels: dict[date, float]
    monthly_drift: float
    synthetic: bool

    def level(self, day: date) -> float:
        month = day.replace(day=1)
        if month <= self.last:
            return self.levels[month]
        return (
            self.levels[self.last]
            + months_between(self.last, month) * self.monthly_drift
        )

    def summary(self) -> dict:
        target = add_months(self.origin, 6)
        return {
            "status": "index_scenario_not_an_appraisal",
            "latest_observation": str(self.last)[:7],
            "origin": str(self.origin),
            "target_month": str(target)[:7],
            "bridge_months": months_between(self.last, self.origin),
            "observed_six_month_change_pct": 100
            * expm1(self.level(self.last) - self.level(add_months(self.last, -6))),
            "flat_six_month_scenario_pct": 0.0,
            "median_drift_six_month_scenario_pct": 100 * expm1(6 * self.monthly_drift),
            "last_observation_to_target_scenario_pct": 100
            * expm1(self.level(target) - self.level(self.last)),
        }


def city_path(releases: list[Release], city: str, origin: date) -> CityPath | None:
    if city not in TRAIN_CITIES:
        raise ValueError("only training cities have a reference")
    visible = [r for r in releases if r.available <= origin]
    if not visible:
        return None
    if len({r.synthetic for r in visible}) != 1:
        raise ValueError("mixed index provenance")
    by_month = {r.month: r for r in visible}
    if len(by_month) != len(visible):
        raise ValueError("duplicate or revised visible index month")
    last = max(by_month)
    if months_between(last, origin) > MAX_RELEASE_LAG:
        return None
    start = add_months(last, -LOOKBACK)
    levels = {start: 0.0}
    changes = []
    for i in range(1, LOOKBACK + 1):
        month = add_months(start, i)
        if month not in by_month:
            return None
        change = log(by_month[month].indices[city] / 100)
        changes.append(change)
        levels[month] = levels[add_months(month, -1)] + change
    return CityPath(city, origin, last, levels, median(changes), visible[0].synthetic)
