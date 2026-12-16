"""Training-city research panel and nested six-month Ridge comparisons."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from datetime import date
from math import log1p
from statistics import median

import numpy as np

from src.analysis.six_month.contracts import (
    TRAIN_CITIES,
    Transaction,
    add_months,
    unique_transactions,
)
from src.analysis.six_month.dataset import (
    AUCTION_FEATURES,
    BASE_FEATURES,
    Example,
    build_examples,
)
from src.analysis.six_month.temporal import validate_examples

from .paired_auction_context import (
    MIN_TRANSACTIONS,
    AuctionContext,
    Group,
    auction_contexts,
)

LOCAL = BASE_FEATURES + AUCTION_FEATURES + ("auction_trend_missing",)
DISTRICT = LOCAL + ("district_change", "district_count", "district_missing")
CITY = DISTRICT + ("city_change", "city_count", "city_missing")
FEATURES = {
    "B_market": BASE_FEATURES,
    "C_local": LOCAL,
    "D_district": DISTRICT,
    "E_city": CITY,
}
PENALTY = 10.0
MASKS = {
    "auction_discount": "auction_missing",
    "auction_trend": "auction_trend_missing",
    "auction_area": "auction_area_missing",
    "district_change": "district_missing",
    "city_change": "city_missing",
}
Labels = dict[tuple[Group, str], list[Transaction]]


def _enrich(row: Example, context: AuctionContext) -> Example:
    district = context.district.median_log_change
    city = context.city_log_change
    # Finite placeholders are always masked before the training-only transform.
    return replace(
        row,
        features={
            **row.features,
            "auction_trend_missing": float(not context.local_trend_available),
            "district_change": 0.0 if district is None else district,
            "district_count": log1p(context.district.paired_communities),
            "district_missing": float(district is None),
            "city_change": 0.0 if city is None else city,
            "city_count": log1p(context.other_districts),
            "city_missing": float(city is None),
        },
    )


def build_panel(
    rows: list[Transaction], origins: list[date]
) -> tuple[list[Example], Labels]:
    """Build features without any future labels. Only resale history selects rows."""
    if any(row.city not in TRAIN_CITIES for row in rows):
        raise ValueError("research panel accepts training cities only")
    labels: Labels = defaultdict(list)
    resale, auctions = [], []
    for row in unique_transactions(rows):
        if row.kind == "resale":
            resale.append(row)
            labels[row.group, row.traded_at.strftime("%Y-%m")].append(row)
        elif row.kind == "auction":
            auctions.append(row)
        else:
            raise ValueError("unknown transaction kind")

    panel: list[Example] = []
    for origin in sorted(set(origins)):
        start = add_months(origin, -6)
        history = [
            r
            for r in resale
            if start < r.traded_at <= origin and r.available_at <= origin
        ]
        assets, contexts = auction_contexts(
            auctions, (r.group for r in history), origin
        )
        # Peer-only locations can supply context but never create a forecast.
        examples = build_examples(
            history + [r for r in assets if r.group in contexts],
            [origin],
            min_count=MIN_TRANSACTIONS,
            input_mode="market_augmented",
        )
        panel.extend(_enrich(row, contexts[row.group]) for row in examples)
    validate_examples(panel)
    return panel, labels


def label_snapshot(
    row: Example, labels: Labels, as_of: date, *, scoring: bool = False
) -> Example:
    """A later arrival must not retroactively erase an earlier training label."""
    if row.target is not None:
        raise ValueError("expected a label-free panel row")
    closed = add_months(row.origin.replace(day=1), 7)
    if closed > as_of:
        return row
    released = labels.get((row.group, row.target_month), [])
    visible = [r for r in released if r.available_at <= as_of]
    # For evaluation keep the stricter full-release target: no partial truth.
    if len(visible) < MIN_TRANSACTIONS or (scoring and len(visible) < len(released)):
        return row
    return replace(
        row,
        target=median(r.unit_price for r in visible),
        target_count=len(visible),
        label_available_at=max(closed, *(r.available_at for r in visible)),
    )


def _standardize(
    train: list[Example], test: list[Example], names: tuple[str, ...]
) -> tuple[np.ndarray, np.ndarray]:
    """An absent trend maps to the fold's observed mean, never to flat movement."""
    rows = train + test
    x = np.asarray([[r.features[k] for k in names] for r in rows], dtype=float)
    if not np.isfinite(x).all():
        raise ValueError("non-finite research features")
    for j, name in enumerate(names):
        if name in MASKS:
            missing = x[:, names.index(MASKS[name])] == 1
            observed = x[: len(train), j][~missing[: len(train)]]
            if not len(observed) or np.ptp(observed) == 0:
                x[:, j] = 0.0
            else:
                x[missing, j] = observed.mean()
    fitting = x[: len(train)]
    # Even a constant repeated float can have a tiny nonzero computed std.
    # Never extrapolate a column whose effect cannot be learned in this fold.
    active = np.ptp(fitting, axis=0) > 0
    x = x[:, active]
    fitting = x[: len(train)]
    design = np.column_stack(
        (np.ones(len(rows)), (x - fitting.mean(axis=0)) / fitting.std(axis=0))
    )
    return design[: len(train)], design[len(train) :]


def predict_fold(
    train: list[Example], test: list[Example], cutoff: date
) -> dict[str, list[float]]:
    rows = train + test
    validate_examples(rows)
    if (
        not train
        or not test
        or any(
            r.group[0] not in TRAIN_CITIES or r.input_mode != "market_augmented"
            for r in rows
        )
    ):
        raise ValueError("requires market history and training cities only")
    if len({r.synthetic for r in rows}) != 1:
        raise ValueError("cannot mix synthetic and real observations")
    if any(
        r.target is None
        or r.origin >= cutoff
        or r.label_available_at is None
        or r.label_available_at > cutoff
        for r in train
    ) or any(r.origin != cutoff or r.target is not None for r in test):
        raise ValueError("requires mature training labels and blind cutoff predictions")

    y = np.log([r.target / r.baseline for r in train])
    baseline = np.array([r.baseline for r in test])
    predictions = {"A_unchanged": baseline.tolist()}
    for name, columns in FEATURES.items():
        fit, forecast = _standardize(train, test, columns)
        regularizer = np.diag([0.0] + [PENALTY] * (fit.shape[1] - 1))
        weights = np.linalg.solve(fit.T @ fit + regularizer, fit.T @ y)
        prices = baseline * np.exp(forecast @ weights)
        if not np.isfinite(prices).all() or (prices <= 0).any():
            raise ValueError("invalid research prediction")
        predictions[name] = prices.tolist()
    return predictions
