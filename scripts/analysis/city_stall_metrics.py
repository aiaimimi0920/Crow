"""Separate early warning value from directional and amplitude performance."""

from __future__ import annotations

from statistics import mean

import numpy as np

from .city_direction_metrics import hit
from .city_paired_study import month_counts
from .city_stall import MODES


def errors(cells: list[dict]) -> dict:
    misses = [c for c in cells if not hit(c, "U")]
    return {
        "n": len(cells),
        "misses": len(misses),
        "error_rate": len(misses) / len(cells) if cells else None,
        "market_relative_to_u": {
            str(side): sum(
                c["market_sign"] * c["forecast_sign"]["U"] == side for c in misses
            )
            for side in (-1, 0, 1)
        },
    }


def attribution(rows: list[dict]) -> dict:
    groups: dict[str, list] = {"both": [], "local": [], "market": [], "neither": []}
    monthly = []
    for w in rows:
        layer = [c for c in w["cities"].values() if c["flags"]]
        for c in layer:
            flags = c["flags"]
            group = ("neither", "local", "market", "both")[flags["L"] + 2 * flags["M"]]
            groups[group].append(c)
        slow = [not hit(c, "U") for c in layer if c["flags"]["L"]]
        rest = [not hit(c, "U") for c in layer if not c["flags"]["L"]]
        if slow and rest:
            monthly.append(mean(slow) - mean(rest))
    return {
        "groups": {k: errors(cells) for k, cells in groups.items()},
        "mixed_months": len(monthly),
        "within_month_error_delta": mean(monthly) if monthly else None,
    }


def brier(rows: list[dict], mode: str) -> dict:
    days = tuple(w["origin"] for w in rows)
    # Include months with no probability in the joint resampling calendar.
    monthly = np.zeros((len(rows), 3))
    for i, w in enumerate(rows):
        for c in w["cities"].values():
            if c["risk"]:
                p = c["risk"][mode]
                y = int(not hit(c, "U"))
                monthly[i] += (1, (p["B"] - y) ** 2, (p["P"] - y) ** 2)
    n, b, p_total = monthly.sum(axis=0)
    intervals = {}
    for length in (12, 24):
        count, old, new = (month_counts(days, length) @ monthly).T
        intervals[length] = (
            np.quantile((new - old) / count, [0.025, 0.975]).tolist()
            if np.all(count > 0)
            else None
        )
    return {
        "n": int(n),
        "B": float(b / n) if n else None,
        "P": float(p_total / n) if n else None,
        "intervals": intervals,
    }


def probability_gate(panel: dict) -> bool:
    for stage in ("initial", "revision"):
        for period in ("all", "recent"):
            for mode in MODES:
                v = panel[stage][period]["brier"][mode]
                if not v["n"] or v["P"] >= v["B"]:
                    return False
    main = panel["initial"]["all"]["brier"]["pooled"]
    return all(i and i[1] < 0 for i in main["intervals"].values())
