"""All-row decision contrasts and separate matched probability comparisons."""

from __future__ import annotations

import numpy as np

from .city_direction_metrics import error, hit, scores
from .city_propagation_metrics import better
from .city_region_metrics import contrasts
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_size_stability import sample

MODELS = ("candidate", "unfiltered")


def probability(rows: list[dict], mode: str) -> dict:
    stats: list[list[float]] = []
    days = []
    for w in rows:
        cs = [c for c in w["cities"].values() if c[mode] is not None]
        if not cs and not stats:
            continue
        days.append(w["origin"])
        stats.append(
            [
                len(cs),
                *(
                    sum((c[mode][k] - hit(c, "union")) ** 2 for c in cs)
                    for k in ("b2", "b3")
                ),
            ]
        )
    if not stats:
        raise ValueError("no matched barometer probabilities")
    monthly = np.array(stats)
    n, a, b = monthly.sum(axis=0)
    bounds = {}
    for size in (12, 24):
        counts, old, new = monthly[sample(days, size)].sum(axis=1).T
        if np.any(counts == 0):
            raise ValueError("empty matched resample")
        bounds[size] = np.quantile((new - old) / counts, [0.025, 0.975]).tolist()
    return {
        "n": int(n),
        "first": days[0],
        "b2": float(a / n),
        "b3": float(b / n),
        "intervals": bounds,
    }


def pairs(cs: list[dict]) -> dict:
    return {k: paired(cs, k, "union") for k in MODELS}


def summary(rows: list[dict]) -> dict:
    if not rows or any(w["cities"].keys() != rows[0]["cities"].keys() for w in rows):
        raise ValueError("unbalanced barometer panel")
    days = [w["origin"] for w in rows]
    months = [list(w["cities"].values()) for w in rows]
    cells = [c for m in months for c in m]
    totals = {
        k: np.array(
            [[sum(hit(c, k) for c in m), sum(error(c, k) for c in m)] for m in months]
        )
        for k in ("union", *MODELS)
    }
    changes = {k: totals[k] - totals["union"] for k in MODELS}
    return {
        "n": len(cells),
        "reference_months": sum(w["basket"] is not None for w in rows),
        "scores": {k: scores(cells, k) for k in totals},
        "pairs": pairs(cells),
        "without_alert": pairs([c for c in cells if c["high_risk"] is False]),
        "by_truth": {
            str(s): pairs([c for c in cells if c["observed_sign"] == s])
            for s in (-1, 0, 1)
        },
        "by_city": {
            k: pairs([w["cities"][k] for w in rows]) for k in rows[0]["cities"]
        },
        "omit_year": {
            y: int(changes["candidate"][[d[:4] != y for d in days], 0].sum())
            for y in sorted({d[:4] for d in days})
        },
        "intervals": contrasts(changes, days, len(cells)),
        **{mode: probability(rows, mode) for mode in ("pooled", "excluded")},
    }


def decision(panel: dict) -> dict:
    direction, calibration = {}, {}
    for stage in ("initial", "revision"):
        for period in ("all", "recent"):
            g = panel[stage][period]
            a, b = g["scores"]["candidate"], g["scores"]["union"]
            label = stage + "_" + period
            direction[label] = (
                better(a, b, stage == "initial")
                and a["directional_n"] >= b["directional_n"]
                and a["mae_pp"] <= b["mae_pp"] + EPSILON_PP
            )
            calibration[label] = all(
                g[k]["b3"] < g[k]["b2"] for k in ("pooled", "excluded")
            )
    full = panel["initial"]["all"]
    direction["truth"] = all(
        full["by_truth"][k]["candidate"]["n"]
        and full["by_truth"][k]["candidate"]["net"] >= 0
        for k in ("-1", "1")
    )
    direction["years"] = min(full["omit_year"].values()) >= 0
    direction["blocks"] = all(
        v["candidate"]["hit_delta_pp"][0] > 0 for v in full["intervals"].values()
    )
    calibration["blocks"] = all(v[1] < 0 for v in full["pooled"]["intervals"].values())
    return {"direction": direction, "probability": calibration}
