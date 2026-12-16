"""Estimate persistence of market-relative returns on released reference prices only."""

from __future__ import annotations

from bisect import insort
from datetime import date
from fractions import Fraction
from math import prod
from statistics import mean

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_relative import GAP, MIN_MONTHS

SCALE = 10**16  # One percentage point in a product of six per-thousand indices.


class Slope:
    def __init__(self) -> None:
        self.ratios: list[tuple[Fraction, int]] = []
        self.total = 0

    def add(self, x: int, y: int) -> None:
        if x:
            insort(self.ratios, (Fraction(y, x), abs(x)))
            self.total += abs(x)

    def estimate(self) -> float | None:
        cumulative = 0
        for ratio, weight in self.ratios:
            cumulative += weight
            if cumulative * 2 >= self.total:
                return min(1.0, max(0.0, float(ratio)))
        return None


def returns(
    cal: Calendar, end: date, at: date, h: int, cities: tuple[str, ...]
) -> dict[str, int]:
    values = []
    for i in range(h):
        day, row = cal[add_months(end, -i)]
        if day > at or row.keys() != set(cities):
            raise ValueError("unpublished price or changed universe")
        values.append(row)
    return {
        k: prod(round(row[k] * 10) for row in values) * 1000 ** (6 - h) - 1000**6
        for k in cities
    }


def centered(r: dict[str, int]) -> dict[str, int]:
    """The other 15 cities' median is one of the middle two of the full 16."""
    lo, hi = sorted(r.values())[7:9]
    return {k: v - (hi if v <= lo else lo) for k, v in r.items()}


class Training:
    def __init__(self, ref: Calendar, stage: str):
        self.ref, self.gap = ref, GAP[stage]
        self.next = add_months(min(ref), 5)
        self.last = date.min
        self.fits = {h: Slope() for h in (3, 6)}
        self.audit: list[dict] = []

    def advance(self, m: date, at: date) -> dict | None:
        if at <= self.last or add_months(at.replace(day=1), -self.gap) != m:
            raise ValueError("invalid spread clock")
        self.last = at
        while add_months(self.next, self.gap + 6) < m:
            origin = add_months(self.next, self.gap)
            end = add_months(origin, 6)
            issue = origin.replace(day=12) if self.gap == 2 else self.ref[self.next][0]
            ready = max(self.ref[add_months(end, -i)][0] for i in range(6))
            if issue.replace(day=1) != origin or not issue < ready <= at:
                raise ValueError("misaligned historical issue or immature returns")
            y = centered(returns(self.ref, end, at, 6, BASKET))
            for h, model in self.fits.items():
                xs = centered(returns(self.ref, self.next, issue, h, BASKET))
                for k in BASKET:
                    model.add(xs[k], y[k])
            self.audit.append(
                {
                    "origin": str(origin)[:7],
                    "issued_on": str(issue),
                    "target_month": str(end)[:7],
                    "label_ready": str(ready),
                }
            )
            self.next = add_months(self.next, 1)
        if len(self.audit) < MIN_MONTHS:
            return None
        slopes = {str(h): model.estimate() for h, model in self.fits.items()}
        if None in slopes.values():
            return None
        centers = {}
        for h in self.fits:
            values = sorted(returns(self.ref, m, at, h, BASKET).values())
            centers[str(h)] = (values[7] + values[8]) / (2 * SCALE)
        return {"slopes": slopes, "centers_pct": centers}


def decide(old: dict, fit: dict | None, local: dict) -> dict:
    pct = {k: old[k] for k in "UFAQ"}
    q = pct["Q"]
    updates = dict.fromkeys("BTSMN", False)
    spread = {}
    if fit:
        market = fit["centers_pct"]["3"]
        aligned = direction(q) * direction(market) > 0
        spread = {h: local[h] - fit["centers_pct"][h] for h in ("3", "6")}
        opposed = {
            h: direction(market + fit["slopes"][h] * v) * direction(q) < 0
            for h, v in spread.items()
        }
        updates["B"] = aligned and all(opposed.values())
        updates["T"] = aligned and all(
            direction(market + v) * direction(q) < 0 for v in spread.values()
        )
        updates["S"] = aligned and opposed["3"]
        updates["M"] = aligned and opposed["6"]
        updates["N"] = all(opposed.values())
    pct.update({k: -q / 2 if flip else q for k, flip in updates.items()})
    return {
        "spread_pp": spread,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(cal: Calendar, training: Training, w: dict) -> dict:
    at = date.fromisoformat(w["issued_on"])
    origin = date.fromisoformat(w["origin"])
    first = origin.replace(day=1)
    m = add_months(first, -training.gap)
    cities = tuple(w["cities"])
    if (
        origin.day != 12
        or not origin <= at < add_months(first, 1)
        or (training.gap == 2) != (at == origin)
        or str(m)[:7] != w["reference_month"]
        or str(add_months(first, 6))[:7] != w["target_month"]
        or cal[m][0] > at
        or (training.gap == 1 and cal[m][0] != at)
        or set(cities) != cal[m][1].keys()
        or set(cities).intersection((*BASKET, *HOLDOUT_CITIES))
    ):
        raise ValueError("misaligned clock or reserved city")
    fit = training.advance(m, at)
    data = {str(h): returns(cal, m, at, h, cities) for h in (3, 6)} if fit else {}
    cells = {
        k: decide(
            w["cities"][k]["forecast_pct"],
            fit,
            {h: r[k] / SCALE for h, r in data.items()},
        )
        for k in cities
    }
    return {
        **{k: w[k] for k in DATES},
        "months": len(training.audit),
        "fit": fit,
        "cities": cells,
    }


def diagnostics(rows: list[dict]) -> dict:
    eligible = [w for w in rows if w["fit"]]
    errors: dict[str, list[float]] = {k: [] for k in ("zero", "raw", "3", "6")}
    for w in eligible:
        for c in w["cities"].values():
            actual = c["observed_pct"] - w["observed_market_pct"]
            errors["zero"].append(abs(actual))
            errors["raw"].append(abs(actual - c["spread_pp"]["3"]))
            for h in ("3", "6"):
                errors[h].append(
                    abs(actual - w["fit"]["slopes"][h] * c["spread_pp"][h])
                )
    return {
        "first": eligible[0]["origin"] if eligible else None,
        "n": len(errors["zero"]),
        "relative_mae_pp": {k: mean(v) if v else None for k, v in errors.items()},
    }
