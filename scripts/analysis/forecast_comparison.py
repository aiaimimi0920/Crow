"""Paired, descriptive rolling comparisons. No holdout or model persistence."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from hashlib import sha256
from itertools import pairwise
from statistics import mean

from src.analysis.six_month.contracts import SPLIT_VERSION, TRAIN_CITIES, Transaction
from src.analysis.six_month.dataset import Example
from src.analysis.six_month.evaluation import metrics
from src.analysis.six_month.temporal import fold_manifest

from .hierarchical_forecast import (
    FEATURES,
    MASKS,
    PENALTY,
    Labels,
    build_panel,
    label_snapshot,
    predict_fold,
)
from .paired_auction_context import (
    MIN_OTHER_COMMUNITIES,
    MIN_OTHER_DISTRICTS,
    MIN_TRANSACTIONS,
)

MODELS = ("A_unchanged", *FEATURES)


def _summary(rows: list[dict]) -> dict:
    scored = [r for r in rows if r["actual"] is not None]
    actual = [r["actual"] for r in scored]
    scores = {name: metrics(actual, [r[name] for r in scored]) for name in MODELS}
    differences = {
        f"{new}_minus_{old}": scores[new]["mae_yuan_sqm"] - scores[old]["mae_yuan_sqm"]
        if scored
        else None
        for old, new in pairwise(MODELS)
    }
    return {
        "predicted": len(rows),
        "scored": len(scored),
        "scores": scores,
        "mae_delta_yuan_sqm": differences,
    }


def _balanced(groups: list[dict]) -> dict:
    valid = [g["mae_delta_yuan_sqm"] for g in groups if g["scored"]]
    return {
        "scored_groups": len(valid),
        "mae_delta_yuan_sqm": {name: mean(g[name] for g in valid) for name in valid[0]}
        if valid
        else None,
    }


def _label_hash(rows: list[Example]) -> str:
    snapshot = [
        [*r.group, str(r.origin), r.target, r.target_count, str(r.label_available_at)]
        for r in rows
        if r.target is not None
    ]
    return sha256(json.dumps(snapshot, allow_nan=False).encode()).hexdigest()


def _fold(
    panel: list[Example], labels: Labels, cutoff: date, evaluation_asof: date
) -> tuple[dict, list[dict]]:
    train = [
        snapshot
        for row in panel
        if row.origin < cutoff
        if (snapshot := label_snapshot(row, labels, cutoff)).target is not None
    ]
    test = [r for r in panel if r.origin == cutoff]
    manifest = fold_manifest(train, test, cutoff)
    manifest["training_label_snapshot_sha256"] = _label_hash(train)
    fold = {"cutoff": str(cutoff), "manifest": manifest}
    if not train or not test:
        fold["status"] = "insufficient_training_or_test_data"
        return fold, []

    predictions = predict_fold(train, test, cutoff)
    scored = [label_snapshot(r, labels, evaluation_asof, scoring=True) for r in test]
    manifest["scored_label_snapshot_sha256"] = _label_hash(scored)
    rows = []
    for i, row in enumerate(scored):
        support = [
            level
            for level, mask in (
                ("local", "auction_trend_missing"),
                ("district", "district_missing"),
                ("city", "city_missing"),
            )
            if not row.features[mask]
        ]
        rows.append(
            {
                "city": row.group[0],
                "support": "+".join(support) or "none",
                "actual": row.target,
                **{name: predictions[name][i] for name in MODELS},
            }
        )
    fold["status"] = (
        "scored"
        if any(r.target is not None for r in scored)
        else "predictions_only_labels_unavailable"
    )
    return fold, rows


def compare(
    rows: list[Transaction],
    origins: list[date],
    cutoffs: list[date],
    evaluation_asof: date,
) -> dict:
    if not rows or not cutoffs or not set(cutoffs).issubset(origins):
        raise ValueError("need observations and a forecast origin for every cutoff")
    if max(cutoffs) > evaluation_asof:
        raise ValueError("evaluation as-of precedes fit cutoff")
    if len({(d.year, d.month) for d in set(cutoffs)}) != len(set(cutoffs)):
        raise ValueError("use one cutoff per month for equal-month comparisons")
    panel, labels = build_panel(rows, origins)
    folds, predictions = [], []
    for cutoff in sorted(set(cutoffs)):
        fold, forecast = _fold(panel, labels, cutoff, evaluation_asof)
        folds.append({**fold, **_summary(forecast)})
        predictions.extend(forecast)

    by_city = {}
    for city in TRAIN_CITIES:
        by_city[city] = {
            "constructed_at_cutoffs": sum(
                r.group[0] == city and r.origin in cutoffs for r in panel
            ),
            **_summary([p for p in predictions if p["city"] == city]),
        }
    strata = defaultdict(list)
    for p in predictions:
        strata[p["support"]].append(p)
    return {
        "protocol": "crow-hierarchical-paired-v1",
        "mode": "training_city_temporal_validation",
        "evidence": "synthetic_pipeline_test_only"
        if rows[0].synthetic
        else "real_data_experimental",
        "split_version": SPLIT_VERSION,
        "input_mode": "market_augmented",
        "label_definition": "resale_cell_median_month_t_plus_6_v1",
        "training_labels": "closed_month_visible_by_each_fit_cutoff_v1",
        "scoring_labels": "closed_month_full_release_available_by_evaluation_asof_v1",
        "origins": [str(d) for d in sorted(set(origins))],
        "evaluation_asof": str(evaluation_asof),
        "minimum_transactions": MIN_TRANSACTIONS,
        "minimum_paired_communities": MIN_OTHER_COMMUNITIES,
        "minimum_other_districts": MIN_OTHER_DISTRICTS,
        "ridge_penalty": PENALTY,
        "features": FEATURES,
        "mean_imputation_masks": MASKS,
        "input_transactions": len(rows),
        "constructed_all_origins": len(panel),
        "folds": folds,
        "overall": _summary(predictions),
        "equal_month": _balanced(folds),
        "equal_city": _balanced(list(by_city.values())),
        "by_city": by_city,
        "by_trend_support": {s: _summary(group) for s, group in sorted(strata.items())},
        "limitations": [
            "Negative MAE deltas favor the added block. Dependent horizons; descriptive only.",
            "Only visible records from one immutable release. Completeness is not certified.",
            "No auction-only pricing, calibrated intervals, causal claim or final holdout.",
        ],
    }
