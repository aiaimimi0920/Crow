"""Measure marginal wins of P and V, preserving the four-city origin as a block."""

from __future__ import annotations

from statistics import mean

import numpy as np

from .city_breadth_metrics import summarize
from .city_credit_metrics import acceptable
from .city_direction_metrics import error, hit, scores
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_size_stability import sample

CONTROLS = ("initial", "pivot", "vote")


def intervals(ws: list[dict]) -> dict:
    if not ws:
        return {}
    months = [list(w["cities"].values()) for w in ws]
    n = sum(map(len, months))
    result: dict[int, dict] = {}
    for size in (12, 24):
        indices = sample([w["origin"] for w in ws], size)
        result[size] = {}
        for ref in CONTROLS:
            wins = np.array(
                [sum(hit(c, "candidate") - hit(c, ref) for c in cs) for cs in months]
            )
            loss = np.array(
                [
                    mean(error(c, "candidate") - error(c, ref) for c in cs)
                    for cs in months
                ]
            )
            result[size][ref] = {
                "hit_delta_pp": (
                    100 * np.quantile(wins[indices].sum(axis=1), [0.025, 0.975]) / n
                ).tolist(),
                "mae_delta_pp": np.quantile(
                    loss[indices].mean(axis=1), [0.025, 0.975]
                ).tolist(),
            }
    return result


def comparison(cells: list[dict]) -> dict:
    return {
        **paired(cells, "candidate", "initial"),
        **{k: scores(cells, k) for k in (*CONTROLS, "candidate")},
        "against": {k: paired(cells, "candidate", k) for k in CONTROLS},
        "by_truth": {
            key: paired(
                [c for c in cells if c["observed_sign"] == sign], "candidate", "initial"
            )
            for key, sign in (("up", 1), ("down", -1), ("flat", 0))
        },
    }


def summary(ws: list[dict], *, blocks: bool = True) -> dict:
    cells = [c for w in ws for c in w["cities"].values()]
    base = summarize(ws, intervals=False)
    return {
        "overall": comparison(cells),
        "by_city": base["by_city"],
        "exclude_year": base["exclude_year"],
        "events": {
            k: comparison([c for c in cells if c["event"] == k])
            for k in ("both", "pivot_only", "vote_only", "neither")
        },
        "size_ready": comparison(
            [c for w in ws if w["size_ready"] for c in w["cities"].values()]
        ),
        "no_size": comparison(
            [c for w in ws if not w["size_ready"] for c in w["cities"].values()]
        ),
        "offsets": [
            paired(
                [
                    c
                    for w in ws
                    if int(w["origin"][5:7]) in (i, i + 6)
                    for c in w["cities"].values()
                ],
                "candidate",
                "initial",
            )
            for i in range(1, 7)
        ],
        "intervals": intervals(ws) if blocks else None,
    }


def improves(o: dict, ref: str) -> bool:
    a, b = o[ref], o["candidate"]
    return (
        b["hits"] > a["hits"]
        and a["balanced"] is not None
        and b["balanced"] is not None
        and b["balanced"] > a["balanced"]
        and b["directional_n"] >= a["directional_n"]
        and o["against"][ref]["mae_delta_pp"] <= EPSILON_PP
    )


def decision(proxy: dict) -> dict:
    main = proxy["initial"]["all"]
    checks = {
        f"{g}_vs_{k}": improves(proxy["initial"][g]["overall"], k)
        for g in ("all", "recent")
        for k in CONTROLS
    }
    checks.update(
        {
            "three_cities": sum(x["net"] > 0 for x in main["by_city"].values()) >= 3,
            "exclude_year": bool(main["exclude_year"])
            and all(x["n"] and x["net"] >= 0 for x in main["exclude_year"].values()),
            "both_signs": all(
                main["overall"]["by_truth"][k]["n"]
                and main["overall"]["by_truth"][k]["net"] >= 0
                for k in ("up", "down")
            ),
            "four_offsets": sum(x["net"] > 0 for x in main["offsets"]) >= 4,
            "revision": all(
                acceptable(proxy["revision"][g], gain=False) for g in ("all", "recent")
            ),
        }
    )
    return {
        "checks": checks,
        "eligible_for_independent_validation": all(checks.values()),
    }
