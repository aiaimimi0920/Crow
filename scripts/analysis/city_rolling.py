"""Descriptive six-month city-index replay. Does not fit a community model."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from math import expm1, log
from statistics import mean, median
from typing import Literal

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_market import LOOKBACK, MAX_RELEASE_LAG, Release, months_between
from .market_release_2026 import BEIJING

Clock = Literal["retrieval", "publication_proxy"]
HORIZON = 6
EPSILON_PP = 1e-10


@dataclass(frozen=True)
class Bulletin:
    release: Release
    published: date

    def __post_init__(self) -> None:
        if (
            not add_months(self.release.month, 1)
            <= self.published
            <= self.release.available
        ):
            raise ValueError(
                "publication must follow month close and not exceed retrieval"
            )


def bulletins(snapshots: list[dict]) -> list[Bulletin]:
    """Convert already validated NBS snapshots without changing their availability."""
    return [
        Bulletin(
            Release(
                date.fromisoformat(s["observation_month"] + "-01"),
                datetime.fromisoformat(s["input_available_at"])
                .astimezone(BEIJING)
                .date(),
                s["city_indices"],
                False,
            ),
            datetime.fromisoformat(s["published_at"]).astimezone(BEIJING).date(),
        )
        for s in snapshots
    ]


def _window(
    indexed: dict[date, Bulletin], origin: date, as_of: date, clock: Clock
) -> dict:
    month = origin.replace(day=1)
    target = add_months(month, HORIZON)
    output: dict = {"origin": str(origin), "target_month": target.strftime("%Y-%m")}
    # Proxy mode selects from current snapshots using the stated release calendar.
    # It never creates a backdated Release, model input, or production artifact.
    visible = {
        m: b
        for m, b in indexed.items()
        if (b.release.available if clock == "retrieval" else b.published) <= origin
    }
    if not visible:
        return {**output, "status": "no_index_visible"}
    last = max(visible)
    lag = months_between(last, month)
    output.update(last_observation=last.strftime("%Y-%m"), release_lag_months=lag)
    if lag > MAX_RELEASE_LAG:
        return {**output, "status": "stale_index"}
    history = [add_months(last, -i) for i in range(LOOKBACK)]
    if not all(m in visible for m in history):
        return {**output, "status": "incomplete_history"}

    # Neither the lag from the last publication to t nor the t index itself
    # belongs to the scored change from t to t+6.
    future = [add_months(month, i) for i in range(1, HORIZON + 1)]
    ready = all(m in indexed and indexed[m].release.available <= as_of for m in future)
    output["target_includes_2026_rebase"] = date(2026, 1, 1) in future
    cells = {}
    for city in TRAIN_CITIES:
        drift = median(log(visible[m].release.indices[city] / 100) for m in history)
        estimate = 100 * expm1(HORIZON * drift)
        cell: dict = {"drift_pct": estimate, "flat_pct": 0.0, "observed_pct": None}
        if ready:
            actual = 100 * expm1(
                sum(log(indexed[m].release.indices[city] / 100) for m in future)
            )
            cell.update(
                observed_pct=actual,
                drift_abs_pp=abs(estimate - actual),
                flat_abs_pp=abs(actual),
            )
        cells[city] = cell
    return {
        **output,
        "status": "paired" if ready else "target_unavailable",
        "cities": cells,
    }


def _loss_reason(cell: dict) -> str:
    """For a strict loss to zero change, same-sign drift must have overshot."""
    if abs(cell["observed_pct"]) <= EPSILON_PP:
        return "observed_flat"
    if cell["drift_pct"] * cell["observed_pct"] < 0:
        return "opposite_direction"
    return "same_direction_overshoot"


def _errors(cells: list[dict]) -> dict:
    if not cells:
        return {
            "n": 0,
            "flat_mae_pp": None,
            "drift_mae_pp": None,
            "drift_minus_flat_pp": None,
            "drift_better_rows": 0,
            "flat_better_rows": 0,
            "tie_rows": 0,
            "drift_loss_reasons": {},
        }
    flat = mean(c["flat_abs_pp"] for c in cells)
    drift = mean(c["drift_abs_pp"] for c in cells)
    wins = sum(c["drift_abs_pp"] < c["flat_abs_pp"] - EPSILON_PP for c in cells)
    losses = [c for c in cells if c["flat_abs_pp"] < c["drift_abs_pp"] - EPSILON_PP]
    return {
        "n": len(cells),
        "flat_mae_pp": flat,
        "drift_mae_pp": drift,
        "drift_minus_flat_pp": drift - flat,
        "drift_better_rows": wins,
        "flat_better_rows": len(losses),
        "tie_rows": len(cells) - wins - len(losses),
        "drift_loss_reasons": dict(Counter(map(_loss_reason, losses))),
    }


def _summarize(windows: list[dict]) -> dict:
    paired = [w for w in windows if w["status"] == "paired"]
    all_cells = [c for w in paired for c in w["cities"].values()]
    by_year = {}
    for year in sorted({w["origin"][:4] for w in paired}):
        by_year[year] = _errors(
            [c for w in paired if w["origin"][:4] == year for c in w["cities"].values()]
        )
    # Each phase uses origin months spaced six months apart; target intervals
    # cannot overlap within a phase. Phases are not independent replicates.
    phases = {}
    for phase in range(1, HORIZON + 1):
        phases[f"{phase:02d}/{phase + HORIZON:02d}"] = _errors(
            [
                c
                for w in paired
                if (date.fromisoformat(w["origin"]).month - phase) % HORIZON == 0
                for c in w["cities"].values()
            ]
        )
    return {
        "origin_counts": dict(Counter(w["status"] for w in windows)),
        "paired_lag_months": dict(
            Counter(str(w["release_lag_months"]) for w in paired)
        ),
        "overall": _errors(all_cells),
        "by_city": {
            city: _errors([w["cities"][city] for w in paired]) for city in TRAIN_CITIES
        },
        "by_origin_year": by_year,
        "by_target_chain": {
            key: _errors(
                [
                    c
                    for w in paired
                    if w["target_includes_2026_rebase"] == includes
                    for c in w["cities"].values()
                ]
            )
            for key, includes in (
                ("includes_2026_01", True),
                ("excludes_2026_01", False),
            )
        },
        "nonoverlapping_phases": phases,
        "windows": windows,
    }


def replay(
    records: list[Bulletin],
    first: date,
    last: date,
    as_of: date,
    *,
    clock: Clock,
    day: int | None,
) -> dict:
    if clock not in ("retrieval", "publication_proxy") or day not in (12, None):
        raise ValueError("unexpected evidence clock or origin schedule")
    if first.day != 1 or last.day != 1 or first > last:
        raise ValueError("require ordered calendar month starts")
    if not records or len({b.release.synthetic for b in records}) != 1:
        raise ValueError("expected one nonempty evidence type")
    indexed = {b.release.month: b for b in records if b.release.available <= as_of}
    if len(indexed) != sum(b.release.available <= as_of for b in records):
        raise ValueError("duplicate or revised month in evaluation snapshot")
    windows = []
    for i in range(months_between(first, last) + 1):
        month = add_months(first, i)
        origin = (
            month.replace(day=day) if day else add_months(month, 1) - timedelta(days=1)
        )
        if origin > as_of:
            raise ValueError("forecast origin after report date")
        windows.append(_window(indexed, origin, as_of, clock))
    return {
        "clock": clock,
        "schedule": "day_12" if day else "month_end",
        "evidence": "synthetic_pipeline_test_only"
        if records[0].release.synthetic
        else (
            "retrieval_time_only"
            if clock == "retrieval"
            else "present_snapshot_publication_calendar_only"
        ),
        **_summarize(windows),
    }
