"""Do not confuse anticipating the next bulletin with getting six months right."""

from __future__ import annotations

import numpy as np

from .city_direction import direction
from .city_direction_metrics import error, hit, scores
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_size_stability import sample

MODELS = ("candidate", "direct")


def nowcast(cells: list[dict]) -> dict:
    rows = []
    detected = missed = false_alarm = 0
    for c in cells:
        if c["step_pct"] is None:
            continue
        pct = {"step": c["step_pct"], "latest": c["forecast_pct"]["latest"]}
        signs = {k: direction(v) for k, v in pct.items()}
        y = direction(c["observed_step_pct"])
        u = c["forecast_sign"]["union"]
        detected += u * y < 0 and u * signs["step"] < 0
        missed += u * y < 0 and u * signs["step"] >= 0
        false_alarm += u * y >= 0 and u * signs["step"] < 0
        rows.append(
            {
                "forecast_pct": pct,
                "forecast_sign": signs,
                "observed_pct": c["observed_step_pct"],
                "observed_sign": y,
            }
        )
    return {
        **paired(rows, "step", "latest"),
        "step": scores(rows, "step"),
        "latest": scores(rows, "latest"),
        "opposes_union": {
            "detected": detected,
            "missed": missed,
            "false_alarm": false_alarm,
        },
    }


def pairs(cells: list[dict]) -> dict:
    return {k: paired(cells, k, "union") for k in MODELS}


def intervals(rows: list[dict]) -> dict:
    months = [list(w["cities"].values()) for w in rows]
    n = sum(map(len, months))
    result: dict[int, dict] = {}
    for length in (12, 24):
        indices = sample([w["origin"] for w in rows], length)
        result[length] = {}
        for key in MODELS:
            deltas = np.array(
                [
                    [
                        sum(hit(c, key) - hit(c, "union") for c in cs),
                        sum(error(c, key) - error(c, "union") for c in cs),
                    ]
                    for cs in months
                ]
            )
            bounds = np.quantile(deltas[indices].sum(axis=1), [0.025, 0.975], axis=0)
            result[length][key] = {
                "hit_delta_pp": (100 * bounds[:, 0] / n).tolist(),
                "mae_delta_pp": (bounds[:, 1] / n).tolist(),
            }
    return result


def summary(rows: list[dict]) -> dict:
    if not rows or any(w["cities"].keys() != rows[0]["cities"].keys() for w in rows):
        raise ValueError("unbalanced propagation sample")
    cells = [c for w in rows for c in w["cities"].values()]
    years = sorted({w["origin"][:4] for w in rows})
    return {
        "n": len(cells),
        "months": len(rows),
        "nowcast": nowcast(cells),
        "scores": {
            k: scores(cells, k) for k in (*MODELS, "union", "initial", "latest")
        },
        "against_union": pairs(cells),
        "by_truth": {
            str(s): pairs([c for c in cells if c["observed_sign"] == s])
            for s in (-1, 0, 1)
        },
        "by_city": {
            k: pairs([w["cities"][k] for w in rows]) for k in rows[0]["cities"]
        },
        "omit_year": {
            y: pairs(
                [c for w in rows if w["origin"][:4] != y for c in w["cities"].values()]
            )
            for y in years
        },
        "intervals": intervals(rows),
    }


def better(x: dict, ref: dict, strict: bool) -> bool:
    if x["balanced"] is None or ref["balanced"] is None:
        return False
    return all(
        x[k] > ref[k] if strict else x[k] >= ref[k] for k in ("hits", "balanced")
    )


def decision(panel: dict) -> dict:
    price, step = {}, {}
    for stage in ("initial", "revision"):
        first = stage == "initial"
        for period in ("all", "recent"):
            key = stage + "_" + period
            g = panel[stage][period]["scores"]
            k, u = g["candidate"], g["union"]
            price[key] = (
                better(k, u, first)
                and k["directional_n"] >= u["directional_n"]
                and k["mae_pp"] <= u["mae_pp"] + EPSILON_PP
            )
            if first:
                price[key + "_controls"] = k["hits"] > max(
                    g["initial"]["hits"], g["latest"]["hits"]
                )
        for period in ("fitted", "recent"):
            s = panel[stage][period]["nowcast"]
            step[stage + "_" + period] = (
                better(s["step"], s["latest"], True) and s["mae_delta_pp"] < -EPSILON_PP
            )
    full = panel["initial"]["all"]
    price["by_truth"] = all(
        full["by_truth"][s]["candidate"]["n"]
        and full["by_truth"][s]["candidate"]["net"] >= 0
        for s in ("-1", "1")
    )
    price["omit_year"] = all(
        v["candidate"]["net"] >= 0 for v in full["omit_year"].values()
    )
    price["blocks"] = all(
        v["candidate"]["hit_delta_pp"][0] > 0 for v in full["intervals"].values()
    )
    return {"half_year": price, "one_month": step}
