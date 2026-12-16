"""Rebuild lag-matched training examples inside each forecast's visible calendar."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from math import expm1, isclose, log
from statistics import mean

import numpy as np

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_direction import direction
from .city_market import LOOKBACK, MAX_RELEASE_LAG, months_between
from .city_rolling import EPSILON_PP, HORIZON, Bulletin, Clock

MIN_MONTHS = 36
PENALTY = 48.0
PRIOR = (0.5, 0.0, 0.0, 0.0)
LOCAL = "local"
MODEL = "ridge"
TRANSFER = "other_labels"
POLICIES = (LOCAL, MODEL, TRANSFER, "half_guard", "median", "latest")


@dataclass(frozen=True)
class Design:
    features: np.ndarray
    labels: np.ndarray
    current: np.ndarray
    recent: np.ndarray
    latest: np.ndarray
    ends: list[str]
    lag: int
    visible_through: str


def _features(history: np.ndarray) -> np.ndarray:
    # Batch of six-month windows, oldest first; axis 2 follows TRAIN_CITIES.
    recent = history[:, -3:].sum(axis=1)
    prior = history[:, :3].sum(axis=1)
    impulse = history[:, -1] - history[:, -3:-1].mean(axis=1)
    peer = np.column_stack(
        [
            np.median(np.delete(impulse, i, axis=1), axis=1)
            for i in range(len(TRAIN_CITIES))
        ]
    )
    return np.tanh(np.stack([recent, prior, 2 * impulse, 2 * peer], axis=-1))


def design(rows: list[Bulletin], origin: date, clock: Clock) -> Design | None:
    if clock not in ("retrieval", "publication_proxy"):
        raise ValueError("unknown clock")
    visible = [
        b.release
        for b in rows
        if (b.release.available if clock == "retrieval" else b.published) <= origin
    ]
    if not visible:
        return None
    months = [r.month for r in visible]
    if months != sorted(set(months)):
        raise ValueError("expected ordered unique visible months")
    last = months[-1]
    lag = months_between(last, origin)
    if not 1 <= lag <= MAX_RELEASE_LAG:
        raise ValueError("unsupported publication lag")
    if len(months) < LOOKBACK or months[-LOOKBACK] != add_months(last, 1 - LOOKBACK):
        raise ValueError("incomplete current history")
    changes = 100 * np.log(
        np.array([[r.indices[c] for c in TRAIN_CITIES] for r in visible]) / 100
    )
    span = LOOKBACK + lag + HORIZON
    # If a publication is delayed, never squeeze the missing month out of a window.
    ends = [
        i
        for i in range(span - 1, len(months))
        if months[i] == add_months(months[i + 1 - span], span - 1)
    ]
    starts = [i + 1 - span for i in ends] + [len(months) - LOOKBACK]
    blocks = np.stack([changes[i : i + LOOKBACK] for i in starts])
    features = _features(blocks)
    target_idx = np.asarray(ends, dtype=int)[:, None] - np.arange(HORIZON)
    observed = 100 * np.expm1(changes[target_idx].sum(axis=1) / 100)
    return Design(
        features=features[:-1],
        labels=np.where(abs(observed) <= EPSILON_PP, 0, np.sign(observed)),
        current=features[-1],
        # Match the frozen comparator exactly at the 0.3% diagnostic boundary.
        recent=np.array(
            [
                100
                * expm1(
                    HORIZON * mean(log(r.indices[c] / 100) for r in visible[-3:]) / 2
                )
                for c in TRAIN_CITIES
            ]
        ),
        latest=changes[-1],
        ends=[str(months[i])[:7] for i in ends],
        lag=lag,
        visible_through=str(last)[:7],
    )


def fit(batch: Design, exclude: int | None = None) -> np.ndarray:
    if len(batch.ends) < MIN_MONTHS:
        raise ValueError("not enough mature months")
    keep = [i for i in range(len(TRAIN_CITIES)) if i != exclude]
    x = batch.features[:, keep].reshape(-1, len(PRIOR))
    y = batch.labels[:, keep].reshape(-1)
    return np.linalg.solve(
        x.T @ x + PENALTY * np.eye(len(PRIOR)), x.T @ y + PENALTY * np.asarray(PRIOR)
    )


def alert(local: float, score: float | None) -> float:
    if score is None or abs(score) <= 1e-12 or direction(local) * score >= 0:
        return local
    return -local / 2


def predict(batch: Design) -> dict:
    trained = len(batch.ends) >= MIN_MONTHS
    weights = fit(batch) if trained else None
    cities = {}
    for i, city in enumerate(TRAIN_CITIES):
        other = fit(batch, exclude=i) if trained else None
        x = batch.current[i]
        score = float(x @ weights) if weights is not None else None
        transfer = float(x @ other) if other is not None else None
        local = float(batch.recent[i])
        cities[city] = {
            "features": x.tolist(),
            "other_weights": other.tolist() if other is not None else None,
            "score": score,
            "other_score": transfer,
            "forecast_pct": {
                LOCAL: local,
                MODEL: alert(local, score),
                TRANSFER: alert(local, transfer),
                "latest": float(np.sign(batch.latest[i])) * abs(local),
            },
        }
    return {
        "trained": trained,
        "lag": batch.lag,
        "last_observation": batch.visible_through,
        "training_target_ends": batch.ends,
        "weights": weights.tolist() if weights is not None else None,
        "cities": cities,
    }


def replay(rows: list[Bulletin], frozen: list[dict], clock: Clock) -> list[dict]:
    result = []
    for old in frozen:
        origin = date.fromisoformat(old["origin"])
        batch = design(rows, origin, clock)
        if batch is None:
            if old["status"] != "no_index_visible":
                raise ValueError("unexpected missing index")
            result.append(dict(old))
            continue
        if batch.visible_through != old.get("last_observation"):
            raise ValueError("changed visible history")
        # No baseline cell or evaluation label is passed to the predictor.
        w = predict(batch)
        w.update({k: old[k] for k in ("origin", "target_month", "status")})
        for city, c in w["cities"].items():
            ref = old["cities"][city]
            estimates = c["forecast_pct"]
            if not isclose(
                estimates[LOCAL],
                ref["forecast_pct"][LOCAL],
                abs_tol=EPSILON_PP,
                rel_tol=0,
            ):
                raise ValueError("changed three-month comparator")
            for key in ("half_guard", "median"):
                estimates[key] = ref["forecast_pct"][key]
            c["forecast_sign"] = {k: direction(v) for k, v in estimates.items()}
            c["observed_pct"] = ref["observed_pct"]
            c["observed_sign"] = ref["observed_sign"]
        result.append(w)
    return result
