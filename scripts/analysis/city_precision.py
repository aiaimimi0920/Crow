"""Tick-scale sensitivity of signed price moves. Warnings never remove a forecast."""

from __future__ import annotations

from datetime import date
from math import expm1, isclose, log, prod
from statistics import median

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_breadth import forecasts
from .city_direction import direction
from .city_market import LOOKBACK
from .city_rolling import EPSILON_PP, Bulletin, Clock

HALF_TICK = 0.05
OTHERS = (1, 2, 4, 5, 6)


def _move(values: list[float], shift: float = 0.0) -> float:
    return 100 * (prod((x + shift) / 100 for x in values) - 1)


def bounds(values: list[float]) -> tuple[float, float]:
    return _move(values, -HALF_TICK), _move(values, HALF_TICK)


def stable(values: list[float]) -> int:
    lo, hi = bounds(values)
    return 1 if lo > EPSILON_PP else -1 if hi < -EPSILON_PP else 0


def signal(latest_first: list[float]) -> dict:
    if len(latest_first) != LOOKBACK:
        raise ValueError("need exactly six visible months")
    recent = latest_first[:3]
    base = _move(recent)
    sign = direction(base)
    votes = {str(k): stable(latest_first[:k]) for k in OTHERS}
    sensitive = stable(recent) == 0
    divergent = votes["2"] * sign < 0
    warning = "tick_sensitive" if sensitive else "divergent" if divergent else None
    flip = (
        sensitive
        and sum(abs(v) for v in votes.values()) >= 3
        and sum(votes.values()) * sign < 0
    )
    d = median(log(x / 100) for x in latest_first)
    guarded = 0.0 if direction(_move(latest_first[:2])) * d < 0 else 100 * expm1(3 * d)
    estimates = {
        "initial": base,
        "candidate": -base if flip else base,
        "half_guard": guarded,
    }
    return {
        "range_pp": list(bounds(recent)),
        "stable_votes": votes,
        "warning": warning,
        "flip": flip,
        "forecast_pct": estimates,
        "forecast_sign": {k: direction(x) for k, x in estimates.items()},
    }


def calls(rows: list[Bulletin], at: date, clock: Clock) -> dict:
    if clock not in ("retrieval", "publication_proxy"):
        raise ValueError("unknown clock")
    visible = {
        b.release.month: b.release.indices
        for b in rows
        if (b.release.available if clock == "retrieval" else b.published) <= at
    }
    if not visible:
        raise ValueError("no index visible at the forecast date")
    last = max(visible)
    history = [add_months(last, -j) for j in range(LOOKBACK)]
    if last not in (add_months(at.replace(day=1), -i) for i in (1, 2)) or not all(
        m in visible for m in history
    ):
        raise ValueError("stale or incomplete precision history")
    return {
        "origin": str(at),
        "last_observation": str(last)[:7],
        "target_month": str(add_months(at.replace(day=1), 6))[:7],
        "cities": {k: signal([visible[m][k] for m in history]) for k in TRAIN_CITIES},
    }


def attach(
    rows: list[Bulletin],
    windows: list[dict],
    stage: str,
    clock: Clock,
    frozen: list[dict] | None = None,
) -> list[dict]:
    if stage not in ("initial", "revision"):
        raise ValueError("unknown stage")
    if frozen is not None and len(frozen) != len(windows):
        raise ValueError("unmatched fixed baseline")
    output = []
    for i, w in enumerate(windows):
        revised = stage == "revision" and w["revised_on"] is not None
        stamp = w["revised_on"] if revised else w["origin"]
        current = calls(rows, date.fromisoformat(stamp), clock)
        if current["target_month"] != w["target_month"]:
            raise ValueError("changed target month")
        for city, c in current["cities"].items():
            expected = w["revision" if revised else "initial"][city]
            if not isclose(
                c["forecast_pct"]["initial"], expected, rel_tol=0, abs_tol=EPSILON_PP
            ):
                raise ValueError("changed three-month signal")
            if frozen is not None:
                reference = frozen[i]
                if (
                    reference["last_observation"] != current["last_observation"]
                    or reference["target_month"] != current["target_month"]
                ):
                    raise ValueError("changed calendar")
                old = reference["cities"][city]["forecast_pct"]["half_guard"]
                if not isclose(
                    c["forecast_pct"]["half_guard"], old, rel_tol=0, abs_tol=EPSILON_PP
                ):
                    raise ValueError("changed guarded signal")
            truth = w["cities"][city]["observed_pct"]
            c.update(observed_pct=truth, observed_sign=direction(truth))
        output.append(current)
    return output


def forward(rows: list[Bulletin], day: date) -> dict:
    old = forecasts(rows, day, day, "retrieval")
    if not old or old["revision"] is not None:
        raise ValueError("expected an initial call only")
    w = calls(rows, day, "retrieval")
    for city, c in w["cities"].items():
        if c["forecast_pct"]["initial"] != old["initial"][city]:
            raise ValueError("changed forward signal")
    return {**w, "clock": "retrieval", "revision": None, "accuracy": None}
