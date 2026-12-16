"""Separate peer synchrony from forecasting and the effect of using a smaller basket."""

from __future__ import annotations

from collections import Counter
from datetime import date

import numpy as np

from .city_analog import GROUPS, project
from .city_breadth_trend import market_outcome
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_direction_metrics import error, hit
from .city_paired_study import decision, intervals, summarize
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_turn_gate import score

PAIRS = ("K-U", "K-F", "K-A", "K-L", "K-R", "A-U", "L-U", "R-U")


def expected(c: dict) -> tuple[float, float]:
    """Average the two possible scores, not the two possible price calls."""
    p = c["random_flips"] / c["random_total"]
    flipped = -c["forecast_pct"]["U"] / 2
    return (
        (1 - p) * hit(c, "U") + p * (direction(flipped) == c["observed_sign"]),
        (1 - p) * error(c, "U") + p * abs(flipped - c["observed_pct"]),
    )


def compare_random(rows: list[dict], cells: list[dict]) -> dict:
    days = tuple(w["origin"] for w in rows)
    control = np.array([expected(c) for c in cells])
    actual = np.array([(hit(c, "K"), error(c, "K")) for c in cells])
    monthly = (actual - control).reshape(len(days), -1, 2).sum(axis=1)
    bounds = intervals(days, {"K-random": monthly}, len(cells))
    return {
        "hits": float(control[:, 0].sum()),
        "mae_pp": float(control[:, 1].mean()),
        "intervals": {length: v["K-random"] for length, v in bounds.items()},
    }


def diagnose(rows: list[dict]) -> dict:
    cells = [c for w in rows for c in w["cities"].values()]

    def outcome(k: str) -> dict:
        return {
            "current": sum(c["opinion"][k] == c["local_sign"] for c in cells),
            "future": sum(c["opinion"][k] == c["observed_sign"] for c in cells),
            "directional_n": sum(c["opinion"][k] != 0 for c in cells),
        }

    return {
        "n": len(cells),
        "raw": {k: outcome(k) for k in ("A", *GROUPS)},
        "sizes": {k: dict(Counter(len(c["peers"][k]) for c in cells)) for k in GROUPS},
        "by_alignment": {
            name: paired(
                [
                    c
                    for w in rows
                    for c in w["cities"].values()
                    if w["market_sign"] * c["observed_sign"] == sign
                ],
                "K",
                "A",
            )
            for name, sign in (("same", 1), ("opposite", -1), ("flat", 0))
        },
    }


def evaluate(
    prices: Calendar, ref: Calendar, prior: dict, stage: str, primary: bool
) -> dict:
    windows = prior["windows"]
    calls = [project(prices, ref, w, stage) for w in windows]
    rows = [score(prices, c, w) for c, w in zip(calls, windows, strict=True)]
    ready = [w for w in rows if w["ready"]]
    if (
        len(rows) != (175 if primary else 156)
        or rows[-70]["origin"] != "2020-07-12"
        or not ready
        or rows[-len(ready) :] != ready
    ):
        raise ValueError("unmatched history or interrupted similarity panel")
    for w in ready:
        w["market_sign"] = market_outcome(ref, w)["observed_sign"]
        last = date.fromisoformat(w["reference_month"] + "-01")
        for city, c in w["cities"].items():
            c["local_sign"] = direction(prices[last][1][city] - 100)
    out: dict = {"windows": rows, "diagnostics": diagnose(ready)}
    for key, group in (
        ("all", rows),
        ("recent", rows[-70:]),
        ("matched", rows[-156:]),
        ("ready", ready),
    ):
        if key == "matched" and not primary:
            continue
        stats = summarize(group, PAIRS)
        if key != "ready" and any(
            stats["scores"][k] != prior[key]["scores"][k] for k in ("U", "F", "A")
        ):
            raise ValueError("changed reference scores")
        cells = [c for w in group for c in w["cities"].values()]
        out[key] = {**stats, "random": compare_random(group, cells)}
    return out


def checks(panel: dict) -> dict:
    gates = decision(panel, "K", ("L", "R"))
    full = panel["initial"]["all"]
    random = full["random"]
    gates["random_hits"] = all(
        v["hit_delta_pp"][0] > 0 for v in random["intervals"].values()
    )
    gates["random_mae"] = full["scores"]["K"]["mae_pp"] <= random["mae_pp"] + EPSILON_PP
    return gates
