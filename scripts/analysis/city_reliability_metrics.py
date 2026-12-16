"""Keep probability losses on paired forecasts separate from all-row direction."""

from __future__ import annotations

from statistics import mean

import numpy as np

from .city_direction_metrics import error, hit, scores
from .city_propagation_metrics import better
from .city_reliability import MODELS
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_size_stability import sample


def loss(c: dict, mode: str, key: str) -> float:
    return (c[mode]["p"][key] - hit(c, "union")) ** 2


def risk(cells: list[dict], mode: str) -> dict:
    result: dict[str, dict] = {}
    errors = sum(not hit(c, "union") for c in cells)
    for flag, name in ((True, "high"), (False, "normal")):
        part = [c for c in cells if c["high_risk"] is flag]
        hits = sum(hit(c, "union") for c in part)
        result[name] = {
            "n": len(part),
            "hits": hits,
            "mean_p": mean(c[mode]["p"]["risk"] for c in part) if part else None,
            "hit_rate": hits / len(part) if part else None,
        }
    high = result["high"]
    return {
        **result,
        "false_alarms": high["hits"],
        "capture": (high["n"] - high["hits"]) / errors if errors else None,
    }


def probability(rows: list[dict], mode: str) -> dict:
    eligible = [
        (w["origin"], [c for c in w["cities"].values() if c[mode] is not None])
        for w in rows
    ]
    first = next((i for i, (_, cs) in enumerate(eligible) if cs), None)
    if first is None:
        raise ValueError("no fitted reliability forecasts")
    days, months = zip(*eligible[first:], strict=True)
    cells = [c for cs in months for c in cs]
    sums = np.array(
        [
            [len(cs), *(sum(loss(c, mode, k) for c in cs) for k in MODELS)]
            for cs in months
        ]
    )
    totals = sums.sum(axis=0)
    intervals = {}
    for size in (12, 24):
        ids = sample(list(days), size)
        n, base, small, model = sums[ids].sum(axis=1).T
        if np.any(n == 0):
            raise ValueError("empty resampled probability panel")
        intervals[size] = {
            k: np.quantile((model - v) / n, [0.025, 0.975]).tolist()
            for k, v in (("base", base), ("small", small))
        }
    return {
        "first": days[0],
        "n": len(cells),
        "brier": {k: float(totals[j] / totals[0]) for j, k in enumerate(MODELS, 1)},
        "risk": risk(cells, mode),
        "intervals": intervals,
    }


def summary(rows: list[dict]) -> dict:
    if not rows or any(w["cities"].keys() != rows[0]["cities"].keys() for w in rows):
        raise ValueError("unbalanced reliability panel")
    days = [w["origin"] for w in rows]
    months = [list(w["cities"].values()) for w in rows]
    cells = [c for m in months for c in m]
    delta = np.array(
        [
            [
                sum(hit(c, "candidate") - hit(c, "union") for c in m),
                sum(error(c, "candidate") - error(c, "union") for c in m),
            ]
            for m in months
        ]
    )
    intervals = {}
    for size in (12, 24):
        changes = delta[sample(days, size)].sum(axis=1)
        q = np.quantile(changes, [0.025, 0.975], axis=0) / len(cells)
        intervals[size] = {
            "hit_delta_pp": (100 * q[:, 0]).tolist(),
            "mae_delta_pp": q[:, 1].tolist(),
        }
    return {
        **paired(cells, "candidate", "union"),
        "scores": {k: scores(cells, k) for k in ("union", "candidate")},
        "pooled": probability(rows, "pooled"),
        "excluded": probability(rows, "excluded"),
        "by_truth": {
            str(s): paired(
                [c for c in cells if c["observed_sign"] == s], "candidate", "union"
            )
            for s in (-1, 0, 1)
        },
        "by_city": {
            k: paired([w["cities"][k] for w in rows], "candidate", "union")
            for k in rows[0]["cities"]
        },
        "omit_year": {
            y: int(delta[[d[:4] != y for d in days], 0].sum())
            for y in sorted({d[:4] for d in days})
        },
        "intervals": intervals,
    }


def separates(risk: dict) -> bool:
    h, n = risk["high"]["hit_rate"], risk["normal"]["hit_rate"]
    return h is not None and n is not None and h < n


def decision(panel: dict) -> dict:
    ranking, extra, direction = {}, {}, {}
    for stage in ("initial", "revision"):
        for period in ("all", "recent"):
            label = stage + "_" + period
            g = panel[stage][period]
            a, b = g["scores"]["candidate"], g["scores"]["union"]
            direction[label] = (
                better(a, b, stage == "initial")
                and a["directional_n"] >= b["directional_n"]
                and a["mae_pp"] <= b["mae_pp"] + EPSILON_PP
            )
            comparisons = [g[k]["brier"] for k in ("pooled", "excluded")]
            ranking[label] = separates(g["pooled"]["risk"]) and all(
                c["risk"] < c["base"] for c in comparisons
            )
            extra[label] = all(c["risk"] < c["small"] for c in comparisons)
    full = panel["initial"]["all"]
    direction["truth"] = all(
        full["by_truth"][s]["n"] and full["by_truth"][s]["net"] >= 0
        for s in ("-1", "1")
    )
    direction["years"] = min(full["omit_year"].values()) >= 0
    direction["blocks"] = all(
        v["hit_delta_pp"][0] > 0 for v in full["intervals"].values()
    )
    for key, gate in (("base", ranking), ("small", extra)):
        gate["blocks"] = all(
            v[key][1] < 0 for v in full["pooled"]["intervals"].values()
        )
    return {"ranking": ranking, "increment": extra, "direction": direction}
