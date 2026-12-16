"""Paired error summaries. A monthly endpoint is not a single-month change."""

from __future__ import annotations

from collections import Counter
from statistics import mean

from src.analysis.six_month.contracts import TRAIN_CITIES

from .city_decay import METHODS, pct
from .city_rolling import EPSILON_PP, HORIZON


def _metrics(cells: list[dict]) -> dict:
    deltas = [c["errors_pp"]["decay"] - c["errors_pp"]["half_guard"] for c in cells]
    better = sum(x < -EPSILON_PP for x in deltas)
    worse = sum(x > EPSILON_PP for x in deltas)
    return {
        "n": len(cells),
        "mae_pp": {
            k: mean(c["errors_pp"][k] for c in cells) if cells else None
            for k in METHODS
        },
        "delta_pp": mean(deltas) if cells else None,
        "better": better,
        "worse": worse,
        "ties": len(cells) - better - worse,
    }


def _interval(cells: list[dict], left: int, right: int) -> dict:
    actual = [pct(c["observed_log"][left:right]) for c in cells]
    return {
        k: mean(
            abs(pct(c["predicted_log"][k][left:right]) - y)
            for c, y in zip(cells, actual, strict=True)
        )
        if cells
        else None
        for k in METHODS
    }


def timeline(cells: list[dict]) -> dict:
    cumulative = [_interval(cells, 0, j) for j in range(1, HORIZON + 1)]
    path = {k: mean(v[k] for v in cumulative) if cells else None for k in METHODS}
    return {
        "n": len(cells),
        "single_mae_pp": [_interval(cells, j, j + 1) for j in range(HORIZON)],
        "cumulative_mae_pp": cumulative,
        "first_three_mae_pp": cumulative[2],
        "last_three_mae_pp": _interval(cells, 3, HORIZON),
        "path_mae_pp": path,
        "shape_delta_pp": mean(v["decay"] - v["equal_total"] for v in cumulative)
        if cells
        else None,
    }


def period(w: dict) -> str:
    if w["target_month"] <= "2014-12":
        return "earlier_only"
    return "boundary" if w["origin"][:7] < "2015-08" else "reviewed"


def summarize(windows: list[dict]) -> dict:
    paired = [w for w in windows if w["status"] == "paired"]
    years = sorted({w["origin"][:4] for w in paired})
    cells = [c for w in paired for c in w["cities"].values()]
    active = [c for c in cells if c["state"] not in ("reverse", "flat")]
    return {
        "origin_counts": dict(Counter(w["status"] for w in windows)),
        "overall": _metrics(cells),
        "active_only": _metrics(active),
        "timeline": timeline(cells),
        "by_city": {
            city: _metrics([w["cities"][city] for w in paired]) for city in TRAIN_CITIES
        },
        "phases": {
            f"{i:02d}/{i + HORIZON:02d}": _metrics(
                [
                    c
                    for w in paired
                    if (int(w["origin"][5:7]) - i) % HORIZON == 0
                    for c in w["cities"].values()
                ]
            )
            for i in range(1, HORIZON + 1)
        },
        "excluding_origin_year": {
            yr: _metrics(
                [
                    c
                    for w in paired
                    if w["origin"][:4] != yr
                    for c in w["cities"].values()
                ]
            )["delta_pp"]
            for yr in years
        },
    }


def decision(proxy: dict) -> dict:
    primary = proxy["day_12"]["periods"]
    reviewed = primary["reviewed"]

    def improved(row: dict) -> bool:
        return bool(row["n"] and row["delta_pp"] < -EPSILON_PP)

    path = reviewed["timeline"]["shape_delta_pp"]
    checks = {
        "reviewed_day_12": improved(reviewed["overall"]),
        "reviewed_month_end": improved(
            proxy["month_end"]["periods"]["reviewed"]["overall"]
        ),
        "reviewed_three_cities": sum(
            improved(row) for row in reviewed["by_city"].values()
        )
        >= 3,
        "earlier_day_12": improved(primary["earlier_only"]["overall"]),
        "path_vs_equal_total": path is not None and path < -EPSILON_PP,
    }
    return {"checks": checks, "candidate_for_further_validation": all(checks.values())}
