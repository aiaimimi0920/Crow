"""Rolling leave-city-out calibration of historical Z errors, separately by schedule."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from statistics import mean

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_breadth_trend import DATES
from .city_direction import direction
from .city_paired_study import month_counts

Key = tuple[int | None, bool | None]


def features(c: dict) -> tuple[int, bool]:
    z = c["forecast_pct"]["Z"]
    bucket = sum(abs(z) >= limit for limit in (0.3, 1, 3))
    return bucket, (c["old"] or 0) * direction(z) < 0


@dataclass
class Pool:
    other: int
    months: int = 0
    counts: dict[Key, list[int]] = field(default_factory=dict)

    def update(self, w: dict, excluded: str) -> None:
        used = False
        for k, c in w["cities"].items():
            s = c["forecast_sign"]["Z"]
            if k == excluded or not s:
                continue
            used = True
            b, f = features(c)
            for key in ((None, None), (b, None), (None, f), (b, f)):
                pair = self.counts.setdefault(key, [0, 0])
                pair[0] += int(s != c["observed_sign"])
                pair[1] += 1
        self.months += int(used)

    def predict(self, c: dict) -> dict | None:
        if self.months < 36 or not c["forecast_sign"]["Z"]:
            return None
        b, f = features(c)
        strength = 6 * self.other

        def rate(key: Key, base: float) -> float:
            errors, n = self.counts.get(key, [0, 0])
            return (errors + strength * base) / (n + strength)

        errors, n = self.counts[None, None]
        constant = (errors + 1) / (n + 2)
        size = rate((b, None), constant)
        return {
            "C": constant,
            "S": size,
            "F": rate((None, f), constant),
            "B": rate((b, f), size),
        }


def decide(c: dict, pool: Pool) -> dict:
    risk = pool.predict(c)
    pct = {k: c["forecast_pct"][k] for k in "UQTDZ"}
    for k, r in zip("BMNX", "BSFC", strict=True):
        pct[k] = pct["Z"] * (-0.5 if risk and risk[r] > 0.5 else 1)
    return {
        "ranks": {},
        "risk": risk,
        "months": pool.months,
        "flip": features(c)[1],
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def roll(ws: list[dict]) -> list[dict]:
    cities = ws[0]["cities"]
    pools = {k: Pool(len(cities) - 1) for k in cities}
    out = []
    cursor = 0
    previous = None
    for w in ws:
        m = date.fromisoformat(w["reference_month"] + "-01")
        if previous and add_months(previous, 1) != m:
            raise ValueError("non-consecutive risk calendar")
        previous = m
        while cursor < len(ws) and ws[cursor]["target_month"] < w["reference_month"]:
            row = ws[cursor]
            if (
                row["label_ready"] >= w["issued_on"]
                or row["issued_on"] >= w["issued_on"]
            ):
                raise ValueError("unpublished training error")
            for k, pool in pools.items():
                pool.update(row, k)
            cursor += 1
        if cursor and ws[cursor - 1]["target_month"] != str(add_months(m, -1))[:7]:
            raise ValueError("training gap")
        out.append(
            {
                **{k: w[k] for k in DATES},
                "train_end": ws[cursor - 1]["target_month"] if cursor else None,
                "cities": {k: decide(c, pools[k]) for k, c in w["cities"].items()},
            }
        )
    return out


def evaluate(ws: list[dict]) -> dict:
    days = tuple(w["origin"] for w in ws)
    months = [[c for c in w["cities"].values() if c["risk"]] for w in ws]
    cells = [c for m in months for c in m]

    def wrong(c: dict) -> bool:
        return bool(c["forecast_sign"]["Z"] != c["observed_sign"])

    def describe(cs: list[dict]) -> dict:
        return {
            "n": len(cs),
            "errors": sum(wrong(c) for c in cs),
            "mean": {k: mean(c["risk"][k] for c in cs) if cs else None for k in "BCSF"},
        }

    losses = {
        k: np.array([sum((wrong(c) - c["risk"][k]) ** 2 for c in m) for m in months])
        for k in "BCSF"
    }
    n = len(cells)
    delta = losses["B"] - losses["S"]
    counts = np.array([len(m) for m in months])
    intervals = {}
    for length in (12, 24):
        draws = month_counts(days, length)
        intervals[length] = np.quantile(
            (draws @ delta) / (draws @ counts), [0.025, 0.975]
        ).tolist()
    omit = {}
    for y in sorted({d[:4] for d in days}):
        keep = np.array([not d.startswith(y) for d in days])
        omit[y] = float(delta[keep].sum() / counts[keep].sum())
    return {
        "first": days[0],
        "last": days[-1],
        "n": n,
        "months": len(days),
        "flipped": describe([c for c in cells if c["flip"]]),
        "stable": describe([c for c in cells if not c["flip"]]),
        "brier": {k: float(v.sum() / n) for k, v in losses.items()},
        "intervals_vs_size": intervals,
        "omit_year_vs_size": omit,
    }


def risk_summary(ws: list[dict]) -> dict:
    ready = [w for w in ws if all(c["months"] >= 36 for c in w["cities"].values())]
    if len(ready) < 70 or ready != ws[-len(ready) :]:
        raise ValueError("incomplete risk period")
    return {"fitted": evaluate(ready), "recent": evaluate(ready[-70:])}
