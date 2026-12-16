"""Calendar effects estimated only from past, non-local index changes."""

from __future__ import annotations

from datetime import date
from itertools import pairwise
from math import expm1, fsum, isclose, log, log1p, prod
from statistics import median

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_direction import direction
from .city_rolling import EPSILON_PP, HORIZON, Bulletin, Clock
from .run_city_pivot import pivot


def residuals(history: list[Bulletin]) -> dict[str, list[tuple[int, float]]]:
    """Each training residual needs six already visible observations on either side."""
    count = max(0, (len(history) - 12) // 12) * 12
    if count < 36:
        return {}
    rows = history[-count - 12 :]
    output = {}
    for city in TRAIN_CITIES:
        changes = [log(b.release.indices[city] / 100) for b in rows]
        points = []
        for i in range(6, len(rows) - 6):
            trend = (
                fsum(changes[i - 5 : i + 6]) + (changes[i - 6] + changes[i + 6]) / 2
            ) / 12
            points.append((rows[i].release.month.month, changes[i] - trend))
        output[city] = points
    return output


def profile(
    training: dict[str, list[tuple[int, float]]], city: str
) -> dict[int, float]:
    buckets: dict[int, list[float]] = {m: [] for m in range(1, 13)}
    for peer, points in training.items():
        if peer != city:
            for m, r in points:
                buckets[m].append(r)
    raw = {m: median(values) for m, values in buckets.items()}
    center = fsum(raw.values()) / 12
    return {m: r - center for m, r in raw.items()}


def predict(rows: list[Bulletin], origin: date, at: date, clock: Clock) -> dict:
    if (
        clock not in ("retrieval", "publication_proxy")
        or origin.day != 12
        or not origin <= at < add_months(origin.replace(day=1), 1)
    ):
        raise ValueError("invalid season calendar")
    base = origin.replace(day=1)
    visible = [
        b
        for b in rows
        if (b.release.available if clock == "retrieval" else b.published) <= at
    ]
    if len(visible) < 3 or any(
        b.release.month != add_months(a.release.month, 1) for a, b in pairwise(visible)
    ):
        raise ValueError("insufficient or nonconsecutive visible history")
    last = visible[-1].release.month
    if last != add_months(base, -2 if origin == at else -1):
        raise ValueError("unexpected last visible observation")
    if at != origin and at != (
        visible[-1].release.available if clock == "retrieval" else visible[-1].published
    ):
        raise ValueError("not first available revision")
    training = residuals(visible[:-3])
    cycles = len(training[TRAIN_CITIES[0]]) // 12 if training else 0
    inputs = visible[-3:]
    future = [add_months(base, j) for j in range(1, HORIZON + 1)]
    cities = {}
    for city in TRAIN_CITIES:
        a = 100 * (prod(b.release.indices[city] / 100 for b in reversed(inputs)) - 1)
        p = pivot(a, inputs[-1].release.indices[city])
        seasonal = profile(training, city) if training else {}
        past = (
            fsum(seasonal[b.release.month.month] for b in inputs) if training else None
        )
        target = fsum(seasonal[m.month] for m in future) if training else None
        s = (
            a
            if past is None or target is None
            else 100 * expm1(log1p(a / 100) - past + target)
        )
        values = {"initial": a, "candidate": s, "pivot": p}
        cities[city] = {
            "forecast_pct": values,
            "forecast_sign": {k: direction(x) for k, x in values.items()},
            "input_season_log": past,
            "target_season_log": target,
            "conflict": direction(a) * direction(s) < 0,
        }
    return {
        "origin": str(origin),
        "issued_on": str(at),
        "last_observation": str(last)[:7],
        "target_month": str(future[-1])[:7],
        "cycles": cycles,
        "training_end": str(visible[-4].release.month)[:7] if training else None,
        "cities": cities,
    }


def reconcile(pred: dict, w: dict, *, forward: bool = False) -> dict:
    for key in ("origin", "last_observation", "target_month", "issued_on"):
        if (not forward or key != "issued_on") and pred[key] != w[key]:
            raise ValueError("different source calendar")
    for city, c in pred["cities"].items():
        old = w["cities"][city]
        for tag, ref in (
            ("initial", "initial"),
            ("pivot", "resale_only" if forward else "candidate"),
        ):
            if (
                not isclose(
                    c["forecast_pct"][tag],
                    old["forecast_pct"][ref],
                    abs_tol=EPSILON_PP,
                    rel_tol=0,
                )
                or c["forecast_sign"][tag] != old["forecast_sign"][ref]
            ):
                raise ValueError("different three-month or pivot baseline")
        if (old["observed_pct"] is None) != forward or (
            old["observed_sign"] is None
        ) != forward:
            raise ValueError("unexpected label status")
        c["observed_pct"] = old["observed_pct"]
        c["observed_sign"] = old["observed_sign"]
    return pred
