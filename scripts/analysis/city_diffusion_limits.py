"""Paired partial-identification intervals; keep uncertain rows in every denominator."""

from __future__ import annotations

import numpy as np

from .city_diffusion_source import CITIES_NEW, GROUPS
from .city_direction import direction
from .city_rolling import EPSILON_PP
from .city_size_stability import sample

FIELDS = (
    "u_hits",
    "f_hits",
    "net",
    "mae_delta_pp",
    "u_mae_pp",
    "f_mae_pp",
    "coverage",
    "up_net",
    "down_net",
)


def bounds(cell: dict) -> np.ndarray:
    y = cell["observed_pct"]
    truth = direction(y)
    cases = []
    for pair in cell["states"]:
        u, f = pair["union"], pair["candidate"]
        if bool(direction(u)) != bool(direction(f)):
            raise ValueError("coverage changed")
        hu, hf = int(direction(u) == truth), int(direction(f) == truth)
        delta = hf - hu
        eu, ef = abs(u - y), abs(f - y)
        cases.append(
            (
                hu,
                hf,
                delta,
                ef - eu,
                eu,
                ef,
                int(bool(direction(u))),
                delta if truth == 1 else 0,
                delta if truth == -1 else 0,
            )
        )
    return np.stack((np.min(cases, axis=0), np.max(cases, axis=0)), axis=-1)


def intervals(rows: list[dict], matrix: np.ndarray) -> dict:
    n = matrix.shape[0] * matrix.shape[1]
    monthly = matrix.sum(axis=1)
    out = {}
    for length in (12, 24):
        ids = sample([w["origin"] for w in rows], length)
        out[length] = {}
        for field, column, scale in (("hit_delta_pp", 2, 100), ("mae_delta_pp", 3, 1)):
            draws = monthly[:, column][ids].sum(axis=1) * scale / n
            out[length][field] = [
                float(np.quantile(draws[:, 0], 0.025)),
                float(np.quantile(draws[:, 1], 0.975)),
            ]
    return out


def summarize(rows: list[dict]) -> dict:
    matrix = np.array([[bounds(w["cities"][k]) for k in CITIES_NEW] for w in rows])
    n = len(rows) * len(CITIES_NEW)
    counts = [
        sum(
            direction(c["observed_pct"]) == s
            for w in rows
            for c in w["cities"].values()
        )
        for s in (1, -1)
    ]
    if not min(counts):
        raise ValueError("cannot bound balanced recall without both classes")
    total = matrix.sum(axis=(0, 1))
    total[3:6] /= n
    years = np.array([w["origin"][:4] for w in rows])
    return {
        "n": n,
        "up_down_counts": counts,
        **dict(zip(FIELDS, total.tolist(), strict=True)),
        "balanced_delta_pp": (
            50 * (total[7] / counts[0] + total[8] / counts[1])
        ).tolist(),
        "groups": {
            group: matrix[:, [CITIES_NEW.index(k) for k in cities], 2]
            .sum(axis=(0, 1))
            .tolist()
            for group, cities in GROUPS.items()
        },
        "omit_year": {
            y: matrix[years != y, :, 2].sum(axis=(0, 1)).tolist()
            for y in sorted(set(years.tolist()))
        },
        "blocks": intervals(rows, matrix),
    }


def decision(revision: dict) -> dict:
    checks = {}
    for period in ("all", "recent"):
        row = revision[period]
        checks[period] = (
            row["net"][0] > 0
            and row["balanced_delta_pp"][0] > 0
            and row["mae_delta_pp"][1] <= EPSILON_PP
        )
    main = revision["all"]
    checks["both_signs"] = min(main["up_net"][0], main["down_net"][0]) >= 0
    for k in ("groups", "omit_year"):
        checks[k] = min(r[0] for r in main[k].values()) >= 0
    return {"checks": checks, "robust_to_gap": all(checks.values())}
