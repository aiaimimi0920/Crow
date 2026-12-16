"""Evaluate the extra value of leadership, including opposite-order placebos."""

from __future__ import annotations

import numpy as np

from .city_direction_metrics import error, hit, scores
from .city_lead import VOTES
from .city_propagation_metrics import better
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_size_stability import sample

PAIRS = {
    "J-U": ("leading", "union"),
    "M-U": ("any", "union"),
    "Z-U": ("lagging", "union"),
    "J-M": ("leading", "any"),
    "J-Z": ("leading", "lagging"),
}


def comparisons(cells: list[dict]) -> dict:
    return {k: paired(cells, *v) for k, v in PAIRS.items()}


def changes(cells: list[dict], key: str) -> dict:
    edited = [
        c for c in cells if c["forecast_sign"][key] != c["forecast_sign"]["union"]
    ]
    return {
        **paired(edited, key, "union"),
        "step_hits": sum(c["forecast_sign"][key] == c["step_sign"] for c in edited),
    }


def intervals(rows: list[dict]) -> dict:
    days = [w["origin"] for w in rows]
    n = len(rows) * len(rows[0]["cities"])
    totals = {
        key: np.array(
            [
                [
                    sum(hit(c, key) for c in w["cities"].values()),
                    sum(error(c, key) for c in w["cities"].values()),
                ]
                for w in rows
            ]
        )
        for key in (*VOTES, "union")
    }
    result: dict[int, dict] = {}
    for size in (12, 24):
        indices = sample(days, size)
        result[size] = {}
        for name, (k, ref) in PAIRS.items():
            deltas = (totals[k] - totals[ref])[indices].sum(axis=1)
            q = np.quantile(deltas, [0.025, 0.975], axis=0)
            result[size][name] = {
                "hit_delta_pp": (q[:, 0] * 100 / n).tolist(),
                "mae_delta_pp": (q[:, 1] / n).tolist(),
            }
    return result


def summary(rows: list[dict]) -> dict:
    if not rows or any(w["cities"].keys() != rows[0]["cities"].keys() for w in rows):
        raise ValueError("unbalanced lead panel")
    cells = [c for w in rows for c in w["cities"].values()]
    years = sorted({w["origin"][:4] for w in rows})
    return {
        "months": len(rows),
        "n": len(cells),
        "scores": {k: scores(cells, k) for k in (*VOTES, "union")},
        "pairs": comparisons(cells),
        "changed": {k: changes(cells, k) for k in VOTES},
        "by_truth": {
            str(s): comparisons([c for c in cells if c["observed_sign"] == s])
            for s in (-1, 0, 1)
        },
        "by_city": {
            k: comparisons([w["cities"][k] for w in rows]) for k in rows[0]["cities"]
        },
        "omit_year": {
            y: comparisons(
                [c for w in rows if w["origin"][:4] != y for c in w["cities"].values()]
            )
            for y in years
        },
        "intervals": intervals(rows),
    }


def decision(panel: dict) -> dict:
    checks = {}
    for stage in ("initial", "revision"):
        for period in ("all", "recent"):
            g = panel[stage][period]["scores"]
            j, u = g["leading"], g["union"]
            checks[stage + "_" + period] = (
                better(j, u, stage == "initial")
                and j["directional_n"] >= u["directional_n"]
                and j["mae_pp"] <= u["mae_pp"] + EPSILON_PP
            )
    full = panel["initial"]["all"]
    checks["controls"] = min(full["pairs"][k]["net"] for k in ("J-M", "J-Z")) > 0
    checks["both_signs"] = all(
        full["by_truth"][s]["J-U"]["n"] and full["by_truth"][s]["J-U"]["net"] >= 0
        for s in ("-1", "1")
    )
    checks["omit_year"] = all(g["J-U"]["net"] >= 0 for g in full["omit_year"].values())
    checks["blocks"] = all(
        g["J-U"]["hit_delta_pp"][0] > 0 for g in full["intervals"].values()
    )
    return checks
