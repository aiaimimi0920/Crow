"""Pair every geographic counterfactual within a month before resampling."""

from __future__ import annotations

import numpy as np

from .city_direction import direction
from .city_direction_metrics import error, hit, scores
from .city_propagation_metrics import better
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_size_stability import sample

PAIRS = {
    "C-U": ("candidate", "union"),
    "C-M": ("candidate", "peer"),
    "L-U": ("local", "union"),
    "M-U": ("peer", "union"),
}


def contrasts(
    monthly: dict[str, np.ndarray], days: list[str], n: int, scale: int = 1
) -> dict:
    out: dict[int, dict] = {}
    for length in (12, 24):
        indices = sample(days, length)
        out[length] = {}
        for key, matrix in monthly.items():
            q = np.quantile(matrix[indices].sum(axis=1), [0.025, 0.975], axis=0)
            out[length][key] = {
                "hit_delta_pp": (100 * q[:, 0] / (n * scale)).tolist(),
                "mae_delta_pp": (q[:, 1] / (n * scale)).tolist(),
            }
    return out


def geography(rows: list[dict]) -> dict:
    n = len(rows) * 8
    result: dict[str, dict] = {}
    deltas = {}
    for key in ("peer", "candidate"):
        # Axis order: month, city, partition. Partition 0 is geographic.
        values = np.array(
            [[c["geography"][key] for c in w["cities"].values()] for w in rows]
        )
        if values.shape != (len(rows), 8, 19):
            raise ValueError("unbalanced geography experiment")
        y = np.array([[c["observed_pct"] for c in w["cities"].values()] for w in rows])
        correct = (
            np.vectorize(direction)(values) == np.vectorize(direction)(y)[:, :, None]
        )
        monthly = np.stack(
            (correct.sum(axis=1), np.abs(values - y[:, :, None]).sum(axis=1)), axis=2
        )
        # Preserve integer hit counts until after the joint draws.
        deltas[key] = 18 * monthly[:, 0] - monthly[:, 1:].sum(axis=1)
        hits, errors = monthly.sum(axis=0).T
        mixed = hits[1:]
        result[key] = {
            "same_hits": int(hits[0]),
            "mixed_mean_hits": float(mixed.mean()),
            "mixed_hits": mixed.astype(int).tolist(),
            "same_mae_pp": float(errors[0] / n),
            "mixed_mean_mae_pp": float(errors[1:].mean() / n),
            "mixed_mae_pp": (errors[1:] / n).tolist(),
            "wins": int(np.sum(mixed < hits[0])),
            "ties": int(np.sum(mixed == hits[0])),
            "hit_delta_pp": float(100 * deltas[key][:, 0].sum() / (18 * n)),
            "mae_delta_pp": float(deltas[key][:, 1].sum() / (18 * n)),
        }
    result["intervals"] = contrasts(deltas, [w["origin"] for w in rows], n, 18)
    return result


def comparisons(cells: list[dict]) -> dict:
    return {k: paired(cells, *v) for k, v in PAIRS.items()}


def summary(rows: list[dict], *, regional: bool = False) -> dict:
    if not rows or any(w["cities"].keys() != rows[0]["cities"].keys() for w in rows):
        raise ValueError("unbalanced regional comparison")
    days = [w["origin"] for w in rows]
    months = [list(w["cities"].values()) for w in rows]
    cells = [c for m in months for c in m]
    totals = {
        k: np.array(
            [[sum(hit(c, k) for c in m), sum(error(c, k) for c in m)] for m in months]
        )
        for k in ("union", "candidate", "peer", "local")
    }
    deltas = {key: totals[k] - totals[ref] for key, (k, ref) in PAIRS.items()}
    return {
        "n": len(cells),
        "months": len(days),
        "scores": {k: scores(cells, k) for k in totals},
        "pairs": comparisons(cells),
        "blocked": paired([c for c in cells if c["vetoed"]], "candidate", "peer"),
        "by_truth": {
            str(s): comparisons([c for c in cells if c["observed_sign"] == s])
            for s in (-1, 0, 1)
        },
        "by_city": {
            k: comparisons([w["cities"][k] for w in rows]) for k in rows[0]["cities"]
        },
        "omit_year": {
            y: int(deltas["C-U"][[d[:4] != y for d in days], 0].sum())
            for y in sorted({d[:4] for d in days})
        },
        "intervals": contrasts(deltas, days, len(cells)),
        **({"geography": geography(rows)} if regional else {}),
    }


def decision(panel: dict) -> dict:
    checks = {}
    for stage in ("initial", "revision"):
        for period in ("all", "recent"):
            g = panel[stage][period]["scores"]
            c, u = g["candidate"], g["union"]
            checks[stage + "_" + period] = (
                better(c, u, stage == "initial")
                and c["directional_n"] >= u["directional_n"]
                and c["mae_pp"] <= u["mae_pp"] + EPSILON_PP
            )
    full = panel["initial"]["all"]
    s = full["scores"]
    checks["controls"] = s["candidate"]["hits"] > max(
        s["peer"]["hits"], s["local"]["hits"]
    )
    checks["both_signs"] = all(
        full["by_truth"][k]["C-U"]["n"] and full["by_truth"][k]["C-U"]["net"] >= 0
        for k in ("-1", "1")
    )
    checks["omit_year"] = min(full["omit_year"].values()) >= 0
    checks["blocks"] = all(
        q["C-U"]["hit_delta_pp"][0] > 0 for q in full["intervals"].values()
    )
    return checks


def region_decision(panel: dict) -> dict:
    checks = {}
    for stage in ("initial", "revision"):
        for period in ("all", "recent"):
            c = panel[stage][period]["geography"]["candidate"]
            checks[stage + "_" + period] = (
                c["hit_delta_pp"] > 0 and c["mae_delta_pp"] <= EPSILON_PP
            )
    blocks = panel["initial"]["all"]["geography"]["intervals"]
    checks["blocks"] = all(
        q["candidate"]["hit_delta_pp"][0] > 0 for q in blocks.values()
    )
    return checks
