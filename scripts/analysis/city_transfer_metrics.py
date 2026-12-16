"""Paired transfer comparisons with joint month blocks across all test cities."""

from __future__ import annotations

from math import ceil
from statistics import mean

import numpy as np

from .city_complement_metrics import improves
from .city_direction_metrics import error, hit, scores
from .city_expectations import stable
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_size_stability import sample
from .city_transfer import Groups

CONTROLS = ("initial", "pivot", "vote", "union", "recency")
SCALES = {"rescaled": "union", "candidate": "median"}
POLICIES = (*CONTROLS, "median", "rescaled", "candidate")
PAIRS = (
    tuple(("candidate", k) for k in CONTROLS)
    + tuple(SCALES.items())
    + tuple((k, "initial") for k in ("pivot", "vote", "union", "recency"))
)


def comparison(cs: list[dict]) -> dict:
    for key, ref in SCALES.items():
        if any(c["forecast_sign"][key] != c["forecast_sign"][ref] for c in cs):
            raise ValueError("amplitude changed direction")
    return {
        **paired(cs, "candidate", "initial"),
        **{k: scores(cs, k) for k in POLICIES},
        "against": {k: paired(cs, "candidate", k) for k in CONTROLS},
        "scales": {key: paired(cs, key, ref) for key, ref in SCALES.items()},
        "versus_initial": {k: paired(cs, k, "initial") for k in CONTROLS[1:]},
    }


def intervals(ws: list[dict]) -> dict:
    months = [list(w["cities"].values()) for w in ws]
    n = sum(map(len, months))
    gains = {k: np.array([sum(hit(c, k) for c in m) for m in months]) for k in POLICIES}
    losses = {
        k: np.array([mean(error(c, k) for c in m) for m in months]) for k in POLICIES
    }
    result: dict[int, dict] = {}
    for length in (12, 24):
        indices = sample([w["origin"] for w in ws], length)
        result[length] = {}
        for key, ref in PAIRS:
            gain = (gains[key] - gains[ref])[indices].sum(axis=1)
            loss = (losses[key] - losses[ref])[indices].mean(axis=1)
            result[length][key + "_vs_" + ref] = {
                "hit_delta_pp": (100 * np.quantile(gain, [0.025, 0.975]) / n).tolist(),
                "mae_delta_pp": np.quantile(loss, [0.025, 0.975]).tolist(),
            }
    return result


def summary(ws: list[dict], groups: Groups) -> dict:
    names = [k for group in groups.values() for k in group]
    if not ws or any(set(w["cities"]) != set(names) for w in ws):
        raise ValueError("unbalanced market panel")
    cells = [c for w in ws for c in w["cities"].values()]
    years = sorted({w["origin"][:4] for w in ws})
    return {
        "overall": comparison(cells),
        "by_city": {k: comparison([w["cities"][k] for w in ws]) for k in names},
        "by_group": {
            g: comparison([w["cities"][k] for w in ws for k in group])
            for g, group in groups.items()
        },
        "by_truth": {
            str(i): comparison([c for c in cells if c["observed_sign"] == i])
            for i in (-1, 1)
        },
        "events": {
            k: comparison([c for c in cells if c["event"] == k])
            for k in ("added", "cancelled", "unchanged")
        },
        "exclude_year": {
            y: paired(
                [c for w in ws if w["origin"][:4] != y for c in w["cities"].values()],
                "candidate",
                "initial",
            )
            for y in years
        },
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
        "intervals": intervals(ws),
    }


def scale_checks(panel: dict, key: str) -> dict:
    checks = {}
    for stage in ("initial", "revision"):
        for period in ("all", "recent"):
            item = panel[stage][period]["overall"]["scales"][key]
            checks[stage + "_" + period] = (
                item["n"] > 0 and item["mae_delta_pp"] < -EPSILON_PP
            )
        group = panel[stage]["all"]
        cities = group["by_city"]
        checks[stage + "_cities"] = sum(
            c["scales"][key]["mae_delta_pp"] < -EPSILON_PP for c in cities.values()
        ) >= ceil(len(cities) * 2 / 3)
        pair = key + "_vs_" + SCALES[key]
        checks[stage + "_blocks"] = all(
            group["intervals"][length][pair]["mae_delta_pp"][1] < -EPSILON_PP
            for length in (12, 24)
        )
    return checks


def decision(panel: dict) -> dict:
    main = panel["initial"]["all"]
    cities = main["by_city"]
    checks = {
        f"{g}_vs_{k}": improves(panel["initial"][g]["overall"], k)
        for g in ("all", "recent")
        for k in CONTROLS
    }
    checks.update(
        {
            "three_or_eight_cities": sum(c["net"] > 0 for c in cities.values())
            >= ceil(len(cities) * 2 / 3),
            "both_signs": all(
                x["n"] > 0 and x["net"] >= 0 for x in main["by_truth"].values()
            ),
            "exclude_year": bool(main["exclude_year"])
            and all(x["net"] >= 0 for x in main["exclude_year"].values()),
            "offsets": sum(item["net"] > 0 for item in main["offsets"]) >= 4,
            "revision": all(
                stable(panel["revision"][g]["overall"], ref)
                for g in ("all", "recent")
                for ref in ("initial", "union")
            ),
        }
    )
    return {
        "direction_checks": checks,
        "direction_passed": all(checks.values()),
        "scale_checks": {k: scale_checks(panel, k) for k in SCALES},
    }
