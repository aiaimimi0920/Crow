"""Compare a release policy with both dates and a matched review budget."""

from __future__ import annotations

from statistics import median

import numpy as np

from .city_direction_metrics import error, hit, scores
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_size_stability import sample
from .city_triage import POLICIES, STRATA

COMPARISONS = {
    "R-I": ("revision", "initial"),
    "L-I": ("small", "initial"),
    "T-I": ("triage", "initial"),
    "T-R": ("triage", "revision"),
    "T-L": ("triage", "small"),
}


def costs(rows: list[dict], policy: str) -> dict:
    def selected(c: dict) -> bool:
        return {
            "initial": False,
            "revision": True,
            "small": c["layer"] == "small",
            "triage": c["review"],
        }[policy]

    delays = [
        [w["delay_days"] for c in w["cities"].values() if selected(c)] for w in rows
    ]
    days = [d for month in delays for d in month]
    n = sum(len(w["cities"]) for w in rows)
    return {
        "reviews": len(days),
        "months": sum(bool(m) for m in delays),
        "review_rate": len(days) / n,
        "city_days": sum(days),
        "mean_per_call": sum(days) / n,
        "mean_if_reviewed": sum(days) / len(days) if days else None,
        "median_if_reviewed": median(days) if days else None,
        "range_if_reviewed": [min(days), max(days)] if days else None,
    }


def monthly(cells: list[dict]) -> list[list[float]]:
    deltas = {}
    for label, (key, ref) in COMPARISONS.items():
        deltas[label] = [
            sum(hit(c, key) - hit(c, ref) for c in cells),
            sum(error(c, key) - error(c, ref) for c in cells),
        ]
    budget = sum(c["review"] for c in cells) / len(cells)
    excess = [
        v - budget * base for v, base in zip(deltas["T-I"], deltas["R-I"], strict=True)
    ]
    return [*deltas.values(), excess]


def contrasts(rows: list[dict]) -> dict:
    days = [w["origin"] for w in rows]
    labels = (*COMPARISONS, "T-random")
    matrix = np.asarray([monthly(list(w["cities"].values())) for w in rows])
    n = len(rows) * len(rows[0]["cities"])
    result: dict[str, dict] = {
        label: {
            "net": float(h),
            "hit_delta_pp": float(100 * h / n),
            "mae_delta_pp": float(e / n),
            "intervals": {},
            "omit_year_net": {},
        }
        for label, (h, e) in zip(labels, matrix.sum(axis=0), strict=True)
    }
    for year in sorted({s[:4] for s in days}):
        counts = matrix[[s[:4] != year for s in days], :, 0].sum(axis=0)
        for label, count in zip(labels, counts, strict=True):
            result[label]["omit_year_net"][year] = float(count)
    for length in (12, 24):
        indices = sample(days, length)
        for i, label in enumerate(labels):
            draws = matrix[:, i, :][indices].sum(axis=1) / n
            result[label]["intervals"][length] = {
                "hit_delta_pp": np.quantile(100 * draws[:, 0], [0.025, 0.975]).tolist(),
                "mae_delta_pp": np.quantile(draws[:, 1], [0.025, 0.975]).tolist(),
            }
    return result


def comparisons(cells: list[dict]) -> dict:
    return {k: paired(cells, *pair) for k, pair in COMPARISONS.items()}


def layer_metrics(cells: list[dict]) -> dict:
    return {
        **paired(cells, "revision", "initial"),
        "initial_errors": sum(not hit(c, "initial") for c in cells),
        "direction_changes": sum(
            c["forecast_sign"]["revision"] != c["forecast_sign"]["initial"]
            for c in cells
        ),
    }


def summary(rows: list[dict]) -> dict:
    if not rows or any(w["cities"].keys() != rows[0]["cities"].keys() for w in rows):
        raise ValueError("unbalanced panel")
    cells = [c for w in rows for c in w["cities"].values()]
    return {
        "n": len(cells),
        "months": len(rows),
        "scores": {k: scores(cells, k) for k in POLICIES},
        "costs": {k: costs(rows, k) for k in POLICIES},
        "pairs": comparisons(cells),
        "by_truth": {
            str(s): comparisons([c for c in cells if c["observed_sign"] == s])
            for s in (-1, 0, 1)
        },
        "by_city": {
            k: comparisons([w["cities"][k] for w in rows]) for k in rows[0]["cities"]
        },
        "layers": {
            k: layer_metrics([c for c in cells if c["layer"] == k]) for k in STRATA
        },
        "contrasts": contrasts(rows),
    }


def decision(panel: dict) -> dict:
    checks = {}
    for period in ("all", "recent"):
        g = panel[period]
        t, i, r = (g["scores"][k] for k in ("triage", "initial", "revision"))
        checks[period + "_budget"] = g["costs"]["triage"]["reviews"] < g["n"]
        checks[period + "_hits"] = (
            t["hits"] > i["hits"]
            and g["contrasts"]["T-random"]["net"] > 0
            and t["hits"] >= max(r["hits"], g["scores"]["small"]["hits"])
        )
        checks[period + "_balanced"] = all(
            s["balanced"] is not None for s in (i, r, t)
        ) and t["balanced"] >= max(i["balanced"], r["balanced"])
        checks[period + "_coverage"] = t["directional_n"] >= max(
            i["directional_n"], r["directional_n"]
        )
        checks[period + "_mae"] = (
            t["mae_pp"] <= min(i["mae_pp"], r["mae_pp"]) + EPSILON_PP
        )
    full = panel["all"]
    checks["both_signs"] = all(
        full["by_truth"][s]["T-I"]["n"] and full["by_truth"][s]["T-I"]["net"] >= 0
        for s in ("-1", "1")
    )
    checks["omit_year"] = min(full["contrasts"]["T-I"]["omit_year_net"].values()) >= 0
    checks["blocks"] = all(
        b["hit_delta_pp"][0] > 0
        for k in ("T-I", "T-random")
        for b in full["contrasts"][k]["intervals"].values()
    )
    return checks
