"""Walk forward using only fully published six-month targets strictly before m."""

from __future__ import annotations

from datetime import date

import numpy as np

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET, votes
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_relative import GAP, MIN_MONTHS
from .city_size_vote import change
from .city_timing import decide as baseline

CONTROLS = ("M", "C", "Q")
KEYS = ("H", *CONTROLS)


def weights(scores: list[int]) -> list[int]:
    """Twice the midrank: use integer sums even when a score is tied."""
    return [1 + sum(int(x <= y) + int(x < y) for x in scores) for y in scores]


def opinions(sides: list[int], fit: dict | None) -> dict:
    equal = direction(sum(sides))
    if not fit:
        return dict.fromkeys(("A", *KEYS), equal)
    out = {"A": equal}
    for key in ("H", "M", "C"):
        ranked = weights(fit[key])
        out[key] = direction(sum(s * r for s, r in zip(sides, ranked, strict=True)))
    cutoff = sorted(fit["H"])[-4]
    out["Q"] = direction(
        sum(s for s, r in zip(sides, fit["H"], strict=True) if r >= cutoff)
    )
    return out


def decide(
    prior: dict, basket: dict | None, sides: list[int], fit: dict | None
) -> dict:
    old = prior["forecast_pct"]
    u, risk = old["U"], prior["high_risk"]
    base = baseline(u, risk, basket, False)["forecast_pct"]
    if any(base[k] != old[k] for k in ("F", "A")):
        raise ValueError("unmatched prior forecast")
    opinion = opinions(sides, fit)
    pct = {k: old[k] for k in ("U", "F", "A")}
    for k in KEYS:
        pct[k] = -u / 2 if risk and opinion[k] * direction(u) < 0 else u
    return {
        "fit": fit,
        "opinion": opinion,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


class Walk:
    def __init__(self, cal: Calendar, ref: Calendar, stage: str):
        self.gap = GAP[stage]
        self.cal = cal
        self.ref = ref
        self.cities = tuple(cal[min(cal)][1])
        if not self.cities or set(self.cities).intersection((*BASKET, *HOLDOUT_CITIES)):
            raise ValueError("reserved or overlapping city")
        self.next = min(ref)
        self.scores = np.zeros((2 * len(self.cities) + 1, len(BASKET)), dtype=np.int64)
        self.count = 0
        self.previous = date.min
        self.last_training: dict | None = None

    def _check(self, m: date, at: date) -> None:
        for cal, cities in ((self.cal, self.cities), (self.ref, BASKET)):
            if m not in cal:
                raise ValueError("gap in training calendar")
            day, values = cal[m]
            if (
                day > at
                or day.replace(day=1) != add_months(m, 1)
                or set(cities) != values.keys()
            ):
                raise ValueError("unpublished or mismatched training data")

    def _learn(self, at: date) -> None:
        h = self.next
        origin = add_months(h, self.gap)
        end = add_months(origin, 6)
        if h not in self.cal or h not in self.ref:
            raise ValueError("missing historical issue")
        issue = origin.replace(day=12) if self.gap == 2 else self.cal[h][0]
        if issue.replace(day=1) != origin or (
            self.gap == 1 and issue != self.ref[h][0]
        ):
            raise ValueError("unmatched historical release")
        self._check(h, issue)
        months = [add_months(origin, i) for i in range(1, 7)]
        for m in months:
            self._check(m, at)
        ready = max(cal[m][0] for cal in (self.cal, self.ref) for m in months)
        if ready <= issue:
            raise ValueError("premature training outcome")
        votes_h = [direction(self.ref[h][1][k] - 100) for k in BASKET]
        local_h = [direction(self.cal[h][1][k] - 100) for k in self.cities]
        future = [direction(change(self.cal, end, 6, k)) for k in self.cities]
        market = direction(sum(direction(change(self.ref, end, 6, k)) for k in BASKET))
        self.scores += np.outer([*future, *local_h, market], votes_h)
        self.count += 1
        self.last_training = {
            "reference_month": str(h)[:7],
            "origin": str(origin)[:7],
            "issued_on": str(issue),
            "target_month": str(end)[:7],
            "label_ready": str(ready),
        }
        self.next = add_months(h, 1)

    def advance(self, last: date, at: date) -> dict | None:
        if at <= self.previous or last != add_months(at.replace(day=1), -self.gap):
            raise ValueError("nonmonotone or mismatched forecast clock")
        # No inclusion of the month being voted on, even if it is already public.
        while add_months(self.next, self.gap + 6) < last:
            self._learn(at)
        self.previous = at
        if self.count < MIN_MONTHS:
            return None
        return {
            k: {
                "H": self.scores[i].tolist(),
                "C": self.scores[i + len(self.cities)].tolist(),
                "M": self.scores[-1].tolist(),
            }
            for i, k in enumerate(self.cities)
        }

    def project(self, w: dict) -> dict:
        origin = date.fromisoformat(w["origin"])
        at = date.fromisoformat(w["issued_on"])
        base = origin.replace(day=1)
        last = add_months(base, -self.gap)
        if (
            origin.day != 12
            or not origin <= at < add_months(base, 1)
            or (self.gap == 2) != (at == origin)
            or (self.gap == 1 and self.cal[last][0] != at)
            or max(m for m, (day, _) in self.cal.items() if day <= at) != last
            or w["target_month"] != str(add_months(base, 6))[:7]
            or w["reference_month"] != str(last)[:7]
            or w["cities"].keys() != set(self.cities)
        ):
            raise ValueError("unexpected forecast date or target panel")
        fit = self.advance(last, at)
        basket = votes(self.ref, last, at)
        if w["basket"] != basket or (not basket and last >= min(self.ref)):
            raise ValueError("unmatched current reference votes")
        sides = (
            [direction(self.ref[last][1][k] - 100) for k in BASKET] if basket else []
        )
        return {
            **{k: w[k] for k in DATES},
            "months": self.count,
            "last_training": self.last_training,
            "fitted": fit is not None,
            "cities": {
                k: decide(c, basket, sides, fit[k] if fit else None)
                for k, c in w["cities"].items()
            },
        }
