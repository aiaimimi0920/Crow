"""Fit ordinary-sale residuals over a time-aligned city path, with optional peers."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import date
from math import exp, isfinite, log
from statistics import median

import numpy as np

from src.analysis.six_month.contracts import (
    TRAIN_CITIES,
    Transaction,
    add_months,
    unique_transactions,
)
from src.analysis.six_month.dataset import Example
from src.analysis.six_month.temporal import validate_examples

from .auction_price_trend import URBAN
from .city_market import CityPath, Release, city_path
from .district_spread import Spread, peer_signals
from .hierarchical_forecast import PENALTY, build_panel, label_snapshot
from .paired_auction_context import Group

MIN_ROWS = 6
MIN_ORIGINS = 3
MIN_COMMUNITIES = 2


@dataclass(frozen=True)
class Observation:
    example: Example
    city_anchor: float
    local_trend: float
    district: Spread


def _observation(
    row: Example, sales: list[Transaction], path: CityPath, district: Spread
) -> Observation:
    # Each trade has a different distance to the target. Normalize its own month,
    # not a fictitious purchase at the forecast origin.
    lower, split = add_months(row.origin, -6), add_months(row.origin, -3)
    recent: list[float] = []
    previous: list[float] = []
    for r in sales:
        if lower < r.traded_at <= row.origin and r.available_at <= row.origin:
            price = r.unit_price * exp(-path.level(r.traded_at))
            (recent if r.traded_at > split else previous).append(price)
    anchor = median(recent) * exp(path.level(add_months(row.origin, 6)))
    return Observation(row, anchor, log(median(recent) / median(previous)), district)


@dataclass(frozen=True)
class Calibration:
    intercept: float
    local_weight: float
    district_weight: float
    district_learned: bool

    def predict(self, point: Observation) -> float:
        effect = self.intercept + self.local_weight * point.local_trend
        if self.district_learned and point.district.value is not None:
            effect += self.district_weight * point.district.value
        result = point.city_anchor * exp(effect)
        if not isfinite(result) or result <= 0:
            raise ValueError("invalid community estimate")
        return result


def _enough(points: list[Observation]) -> bool:
    return (
        len(points) >= MIN_ROWS
        and len({p.example.origin for p in points}) >= MIN_ORIGINS
        and len({p.example.group for p in points}) >= MIN_COMMUNITIES
    )


def calibrate(
    points: list[Observation], cutoff: date, *, peers: bool
) -> Calibration | None:
    rows = [p.example for p in points]
    validate_examples(rows)
    if not rows:
        return None
    if len({(r.group[0], r.synthetic) for r in rows}) != 1 or any(
        r.group[0] not in TRAIN_CITIES
        or r.group[1] not in URBAN[r.group[0]]
        or r.origin >= cutoff
        or r.target is None
        or r.label_available_at is None
        or r.label_available_at > cutoff
        or r.input_mode != "market_augmented"
        for r in rows
    ):
        raise ValueError("requires one city's mature market observations")
    if not _enough(points):
        return None
    supported = [p for p in points if p.district.value is not None]
    # Require variation across district-months, not just multiple focal keys.
    learn = (
        peers
        and _enough(supported)
        and len({(p.example.group[1], p.example.origin) for p in supported})
        >= MIN_ORIGINS
    )
    fill = float(np.mean([p.district.value for p in supported])) if learn else 0.0
    x = np.asarray(
        [
            [
                p.local_trend,
                p.district.value if learn and p.district.value is not None else fill,
            ]
            for p in points
        ]
    )
    if learn and np.ptp([p.district.value for p in supported]) < 1e-10:
        x[:, 1] = 0.0
        learn = False
    y = np.log([p.example.target / p.city_anchor for p in points])
    if not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError("non-finite calibration data")
    # Training-mean imputation gives unobserved spreads zero standardized weight.
    # At inference an absent spread uses the separate local-only model.
    center, scale = x.mean(axis=0), x.std(axis=0)
    inactive = scale < 1e-10
    scale[inactive] = 1.0
    z = (x - center) / scale
    z[:, inactive] = 0.0
    weights = (
        np.linalg.solve(z.T @ z + PENALTY * np.eye(2), z.T @ (y - y.mean())) / scale
    )
    return Calibration(
        float(y.mean() - weights @ center), float(weights[0]), float(weights[1]), learn
    )


def estimate(
    rows: list[Transaction], releases: list[Release], origins: list[date], cutoff: date
) -> dict:
    """Return no price without both a current market anchor and mature calibration."""
    if cutoff not in origins or any(d > cutoff for d in origins):
        raise ValueError("origins must end at the prediction cutoff")
    if len({d.replace(day=1) for d in origins}) != len(origins):
        raise ValueError("use one origin per calendar month")
    if any(r.city not in TRAIN_CITIES for r in rows):
        raise ValueError("training cities only")
    if len({r.synthetic for r in rows} | {s.synthetic for s in releases}) > 1:
        raise ValueError("mixed synthetic and real evidence")
    sales: dict[Group, list[Transaction]] = defaultdict(list)
    auctions = []
    for row in unique_transactions(rows):
        if row.kind == "resale":
            sales[row.group].append(row)
        elif row.kind == "auction":
            auctions.append(row)
        else:
            raise ValueError("unrecognized market evidence")

    panel, labels = build_panel([s for group in sales.values() for s in group], origins)
    by_fold: dict[tuple[str, date], list[Example]] = defaultdict(list)
    for row in panel:
        if row.group[1] in URBAN[row.group[0]]:
            by_fold[row.group[0], row.origin].append(row)
    result = {}
    for city in TRAIN_CITIES:
        train: list[Observation] = []
        test: list[Observation] = []
        current = None
        eligible_index_origins = 0
        for origin in sorted(set(origins)):
            path = city_path(releases, city, origin)
            if path is None:
                continue
            if origin == cutoff:
                current = path
            elif add_months(origin.replace(day=1), 7) <= cutoff:
                eligible_index_origins += 1
            examples = by_fold[city, origin]
            if not examples:
                continue
            spreads = peer_signals(auctions, {r.group for r in examples}, path)
            for example in examples:
                if origin < cutoff:
                    example = label_snapshot(example, labels, cutoff)
                    if example.target is None:
                        continue
                point = _observation(
                    example, sales[example.group], path, spreads[example.group]
                )
                (test if origin == cutoff else train).append(point)
        known = {
            k
            for k, history in sales.items()
            if k[0] == city
            and any(s.available_at <= cutoff and s.traded_at <= cutoff for s in history)
        }
        urban = {k for k in known if k[1] in URBAN[city]}
        anchors = len(by_fold[city, cutoff])
        local = calibrate(train, cutoff, peers=False)
        full = calibrate(train, cutoff, peers=True)
        predictions = []
        for point in test:
            if local is None or full is None:
                continue
            apply = full.district_learned and point.district.value is not None
            base = local.predict(point)
            predictions.append(
                {
                    "group": list(point.example.group),
                    "target_month": point.example.target_month,
                    "unchanged_yuan_sqm": point.example.baseline,
                    "city_aligned_yuan_sqm": point.city_anchor,
                    "without_district_yuan_sqm": base,
                    "district_evidence": asdict(point.district),
                    "district_model_used": apply,
                    "estimated_yuan_sqm": full.predict(point) if apply else base,
                }
            )
        blockers = []
        if not current:
            blockers.append("missing_or_stale_city_series")
        if not anchors:
            blockers.append("no_eligible_ordinary_history")
        if eligible_index_origins < MIN_ORIGINS:
            blockers.append("insufficient_historical_index_vintages")
        if not local:
            blockers.append("insufficient_mature_calibration")
        result[city] = {
            "city": current.summary() if current else None,
            "known_resale_groups": len(known),
            "outside_urban_scope": len(known - urban),
            "insufficient_history": len(urban) - anchors,
            "current_anchors": anchors,
            "mature_origins_with_visible_index": eligible_index_origins,
            "training_rows": len(train),
            "training_origins": len({p.example.origin for p in train}),
            "district_status_counts": dict(Counter(p.district.status for p in test)),
            "district_model": asdict(full) if full and full.district_learned else None,
            "valuation_blockers": blockers,
            "predictions": predictions,
        }
    return result
