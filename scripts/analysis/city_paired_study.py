"""Reusable same-coverage contrasts for balanced city-by-origin experiments."""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from .city_direction_metrics import error, hit, scores
from .city_propagation_metrics import better
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_size_stability import sample
from .city_turn_gate import checks


@lru_cache(maxsize=12)
def month_counts(days: tuple[str, ...], length: int) -> np.ndarray:
    """Keep the original joint draws; use their month multiplicities for all policies."""
    ids = sample(list(days), length)
    if ids.shape[1] != len(days):
        raise ValueError("unexpected month sample")
    offset = np.arange(len(ids))[:, None] * len(days)
    counts = np.bincount((offset + ids).ravel(), minlength=ids.size).reshape(ids.shape)
    result = counts.astype(np.uint8 if len(days) < 256 else np.int64)
    result.setflags(write=False)
    return result


def intervals(days: tuple[str, ...], deltas: dict[str, np.ndarray], n: int) -> dict:
    # One small 2-column block per pair rather than materialising every resampled panel.
    monthly = np.column_stack(list(deltas.values()))
    out = {}
    for length in (12, 24):
        series = month_counts(days, length) @ monthly
        bounds = np.quantile(series, [0.025, 0.975], axis=0)
        out[length] = {
            key: {
                "hit_delta_pp": (100 * bounds[:, 2 * i] / n).tolist(),
                "mae_delta_pp": (bounds[:, 2 * i + 1] / n).tolist(),
            }
            for i, key in enumerate(deltas)
        }
    return out


def summarize(rows: list[dict], pairs: tuple[str, ...]) -> dict:
    if (
        not rows
        or not rows[0]["cities"]
        or any(w["cities"].keys() != rows[0]["cities"].keys() for w in rows)
    ):
        raise ValueError("unbalanced comparison panel")
    names = {p: p.split("-") for p in pairs}
    keys = list(dict.fromkeys(k for pair in names.values() for k in pair))
    days = tuple(w["origin"] for w in rows)
    cells = [c for w in rows for c in w["cities"].values()]
    if any(
        bool(c["forecast_sign"][k]) != bool(c["forecast_sign"]["U"])
        for c in cells
        for k in keys
    ):
        raise ValueError("paired direction coverage changed")

    def compare(cs: list[dict]) -> dict:
        return {p: paired(cs, a, b) for p, (a, b) in names.items()}

    monthly = {
        k: np.array([(hit(c, k), error(c, k)) for c in cells])
        .reshape(len(days), -1, 2)
        .sum(axis=1)
        for k in keys
    }
    delta = {p: monthly[a] - monthly[b] for p, (a, b) in names.items()}
    return {
        "n": len(cells),
        "first": days[0],
        "last": days[-1],
        "scores": {k: scores(cells, k) for k in keys},
        "pairs": compare(cells),
        "by_truth": {
            str(s): compare([c for c in cells if c["observed_sign"] == s])
            for s in (-1, 0, 1)
        },
        "from_u": {
            str(s): compare([c for c in cells if c["forecast_sign"]["U"] == s])
            for s in (-1, 1)
        },
        "by_city": {
            k: compare([w["cities"][k] for w in rows]) for k in rows[0]["cities"]
        },
        "omit_year": {
            y: {
                p: int(a[[d[:4] != y for d in days], 0].sum()) for p, a in delta.items()
            }
            for y in sorted({d[:4] for d in days})
        },
        "intervals": intervals(days, delta, len(cells)),
    }


def decision(panel: dict, rule: str, controls: tuple[str, ...]) -> dict:
    gates = checks(panel, rule)
    for stage in ("initial", "revision"):
        for period in ("all", "recent"):
            g = panel[stage][period]["scores"]
            x, ref = g[rule], g["A"]
            gates[f"{stage}_{period}_A"] = (
                better(x, ref, False)
                and (stage != "initial" or x["hits"] > ref["hits"])
                and x["directional_n"] >= ref["directional_n"]
                and x["mae_pp"] <= ref["mae_pp"] + EPSILON_PP
            )
    full = panel["initial"]["all"]["scores"]
    for control in controls:
        gates[f"beat_{control}"] = full[rule]["hits"] > full[control]["hits"]
    return gates
