"""Prequential probabilities of U being right, with delayed outcome release."""

from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_calibration import MIN_ORIGINS
from .city_direction import direction
from .city_transfer import Groups

MODELS = ("base", "small", "risk")


def strata(u: float, warning: bool | None) -> tuple[str, str, str]:
    small = abs(u) < 0.3
    return (
        "all",
        "small" if small else "large",
        "high" if small or warning is True else "normal",
    )


@dataclass
class History:
    months: int = 0
    rows: Counter[str] = field(default_factory=Counter)
    wins: Counter[str] = field(default_factory=Counter)
    through: str | None = None

    def add(self, w: dict, cities: tuple[str, ...], at: str) -> None:
        if w["label_ready"] > at or (self.through and self.through >= w["origin"]):
            raise ValueError("premature or repeated reliability label")
        before = self.rows["all"]
        for k in cities:
            c = w["cities"][k]
            u = c["forecast_pct"]["union"]
            if not direction(u):
                continue
            keys = strata(u, c["warning"])
            self.rows.update(keys)
            if direction(u) == c["observed_sign"]:
                self.wins.update(keys)
        if self.rows["all"] != before:
            self.months += 1
            self.through = w["origin"]

    def estimate(self, u: float, warning: bool | None) -> dict | None:
        if self.months < MIN_ORIGINS or direction(u) == 0:
            return None
        estimates: dict[str, float] = {}
        counts = {}
        for model, key in zip(MODELS, strata(u, warning), strict=True):
            n, h = self.rows[key], self.wins[key]
            counts[model] = (h, n)
            estimates[model] = (h + 1) / (n + 2) if n else estimates["base"]
        return {
            "through": self.through,
            "months": self.months,
            "counts": counts,
            "p": estimates,
        }


def forecast(u: float, warning: bool | None, same: History, other: History) -> dict:
    fit = same.estimate(u, warning)
    q = -u / 2 if fit is not None and fit["p"]["risk"] < 0.5 else u
    return {
        "warning": warning,
        "high_risk": strata(u, warning)[2] == "high" if direction(u) else None,
        "pooled": fit,
        "excluded": other.estimate(u, warning),
        "forecast_pct": {"union": u, "candidate": q},
        "forecast_sign": {"union": direction(u), "candidate": direction(q)},
    }


def replay(
    windows: list[dict], groups: Groups, warnings: list[dict], stage: str
) -> list[dict]:
    """One queue per release schedule; never consult an unripe training outcome."""
    all_cities = tuple(k for g in groups.values() for k in g)
    if len(set(all_cities)) != len(all_cities) or any(
        len(g) != 4 for g in groups.values()
    ):
        raise ValueError("reliability requires disjoint quartets")
    pooled = {g: History() for g in groups}
    excluded = {k: History() for k in all_cities}
    pending: deque[dict] = deque()
    output: list[dict] = []
    for w, flags in zip(windows, warnings, strict=True):
        day = date.fromisoformat(w["origin"])
        first = day.replace(day=1)
        at = w["issued_on"]
        issued = date.fromisoformat(at)
        if (
            day.day != 12
            or stage not in ("initial", "revision")
            or not day <= issued < add_months(first, 1)
            or (day == issued) != (stage == "initial")
            or date.fromisoformat(w["label_ready"]).replace(day=1)
            != add_months(first, 7)
            or w["target_month"] != str(add_months(first, 6))[:7]
            or (output and str(add_months(day, -1)) != output[-1]["origin"])
            or w["cities"].keys() != set(all_cities)
            or flags.keys() != w["cities"].keys()
        ):
            raise ValueError("unaligned reliability panel")
        while pending and pending[0]["label_ready"] <= at:
            mature = pending.popleft()
            for group, cities in groups.items():
                pooled[group].add(mature, cities, at)
                for k in cities:
                    excluded[k].add(mature, tuple(i for i in cities if i != k), at)
        cells = {}
        for group, cities in groups.items():
            for k in cities:
                c = w["cities"][k]
                u = c["forecast_pct"]["union"]
                pred = forecast(u, flags[k], pooled[group], excluded[k])
                cells[k] = {
                    **pred,
                    "observed_pct": c["observed_pct"],
                    "observed_sign": c["observed_sign"],
                }
        row = {
            **{k: w[k] for k in ("origin", "issued_on", "target_month", "label_ready")},
            "cities": cells,
        }
        pending.append(row)
        output.append(row)
    return output
