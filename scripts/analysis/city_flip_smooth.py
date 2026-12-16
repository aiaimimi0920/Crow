"""Shared log-odds change for flips, with no city or size interactions."""

from __future__ import annotations

from datetime import date
from math import exp
from statistics import mean

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_breadth_trend import DATES
from .city_direction import direction
from .city_paired_study import month_counts

MODELS = {"B": (0, 1, 2), "M": (0, 1, 2), "N": (0, 1), "X": (0, 2)}


def fit(x: np.ndarray, y: np.ndarray, weights: np.ndarray) -> np.ndarray:
    design = np.vstack([x, np.eye(1, x.shape[1]).repeat(2, axis=0)])
    targets = np.r_[y, 0.0, 1.0]
    wt = np.r_[weights, 1.0, 1.0]
    penalty = np.full(x.shape[1], 6.0)
    penalty[0] = 0
    beta = np.zeros(x.shape[1])
    for _ in range(32):
        logits = design @ beta
        p = np.exp(-np.logaddexp(0.0, -logits))
        gradient = design.T @ (wt * (p - targets)) + penalty * beta
        if np.max(abs(gradient)) < 1e-9:
            return beta
        curvature = wt * p * (1 - p)
        hessian = design.T @ (curvature[:, None] * design) + np.diag(penalty)
        beta -= np.linalg.solve(hessian, gradient)
    raise ValueError("unconverged error model")


def predictors(c: dict) -> list[float]:
    return [1.0, 1 / (1 + abs(c["forecast_pct"]["Z"])), float(c["flip"])]


def predict(
    c: dict, training: tuple[np.ndarray, np.ndarray, np.ndarray] | None
) -> dict:
    pct = {k: c["forecast_pct"][k] for k in "UQTDZ"}
    pct.update(dict.fromkeys("BMNX", pct["Z"]))
    risk = None
    fits = {}
    if c["risk"]:
        if training is None:
            raise ValueError("no prior data")
        x, y, w = training
        row = np.array(predictors(c))
        risk = {"H": c["risk"]["B"], **{k: c["risk"][k] for k in "CSF"}}
        for k, cols in MODELS.items():
            coef = fit(x[:, cols], y, np.ones_like(w) if k == "M" else w)
            fits[k] = coef.tolist()
            eta = float(coef @ row[list(cols)])
            risk[k] = 1 / (1 + exp(-eta))
            if risk[k] > 0.5:
                pct[k] = -pct["Z"] / 2
    return {
        "ranks": {},
        "risk": risk,
        "weights": fits,
        "flip": c["flip"],
        "months": c["months"],
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def roll(ws: list[dict]) -> list[dict]:
    data = []
    cursor = 0
    out = []
    for i, w in enumerate(ws):
        m = date.fromisoformat(w["reference_month"] + "-01")
        while cursor < i and ws[cursor]["target_month"] < w["reference_month"]:
            a = ws[cursor]
            if a["label_ready"] >= w["issued_on"]:
                raise ValueError("unpublished error")
            for j, c in enumerate(a["cities"].values()):
                z = c["forecast_sign"]["Z"]
                if z:
                    data.append(
                        [cursor, j, *predictors(c), int(z != c["observed_sign"])]
                    )
            cursor += 1
        if cursor and (
            ws[cursor - 1]["target_month"] != str(add_months(m, -1))[:7]
            or w["train_end"] != ws[cursor - 1]["target_month"]
        ):
            raise ValueError("different training clock")
        if list(w["cities"]) != list(ws[0]["cities"]):
            raise ValueError("city order changed")
        samples = np.array(data)
        cells = {}
        for j, (k, c) in enumerate(w["cities"].items()):
            training = None
            if c["risk"]:
                train = samples[samples[:, 1] != j]
                if len(np.unique(train[:, 0])) != c["months"] or c["months"] < 36:
                    raise ValueError("changed mature sample")
                training = (
                    train[:, 2:5],
                    train[:, 5],
                    np.exp2((train[:, 0] + 1 - cursor) / 36),
                )
            cells[k] = predict(c, training)
        out.append(
            {**{k: w[k] for k in DATES}, "train_end": w["train_end"], "cities": cells}
        )
    return out


def evaluate(ws: list[dict]) -> dict:
    days = tuple(w["origin"] for w in ws)
    months = [[c for c in w["cities"].values() if c["risk"]] for w in ws]
    counts = np.array([len(m) for m in months])

    def wrong(c: dict) -> bool:
        return bool(c["forecast_sign"]["Z"] != c["observed_sign"])

    losses = {
        k: np.array([sum((wrong(c) - c["risk"][k]) ** 2 for c in m) for m in months])
        for k in "BMNXHCSF"
    }

    def describe(flag: bool) -> dict:
        cs = [c for m in months for c in m if c["flip"] == flag]
        return {
            "n": len(cs),
            "errors": sum(wrong(c) for c in cs),
            "mean": {k: mean(c["risk"][k] for c in cs) if cs else None for k in losses},
        }

    comparisons = {}
    for k in "HSN":
        delta = losses["B"] - losses[k]
        omit = {}
        for y in sorted({d[:4] for d in days}):
            keep = np.array([not d.startswith(y) for d in days])
            omit[y] = float(delta[keep].sum() / counts[keep].sum())
        intervals = {}
        for length in (12, 24):
            draws = month_counts(days, length)
            intervals[length] = np.quantile(
                (draws @ delta) / (draws @ counts), [0.025, 0.975]
            ).tolist()
        comparisons[k] = {"omit": omit, "intervals": intervals}
    return {
        "first": days[0],
        "last": days[-1],
        "n": int(counts.sum()),
        "months": len(days),
        "flipped": describe(True),
        "stable": describe(False),
        "brier": {k: float(v.sum() / counts.sum()) for k, v in losses.items()},
        "against": comparisons,
    }


def risk_summary(ws: list[dict], base: dict) -> dict:
    ready = [w for w in ws if all(c["months"] >= 36 for c in w["cities"].values())]
    result = {"fitted": evaluate(ready), "recent": evaluate(ready[-70:])}
    for key, v in result.items():
        old = base[key]
        if any(v[k] != old[k] for k in ("first", "last", "n", "months")) or any(
            old["brier"][k] != v["brier"]["H" if k == "B" else k] for k in "BCSF"
        ):
            raise ValueError("changed baseline risk")
    return result
