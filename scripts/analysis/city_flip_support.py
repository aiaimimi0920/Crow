"""Learn whether the visible local and reference price directions confirm Z."""

from __future__ import annotations

from datetime import date
from math import exp

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_flip_smooth import fit, predictors
from .city_size_vote import change

MODELS = {
    "B": (0, 1, 2, 3, 4, 5, 6),
    "M": (0, 1, 2, 5, 6),
    "N": (0, 1, 2, 3, 4),
    "X": (0, 1, 2),
}


def features(cal: Calendar, ref: Calendar, w: dict) -> dict[str, list[float]]:
    m = date.fromisoformat(w["reference_month"] + "-01")
    at = date.fromisoformat(w["issued_on"])
    for lag in range(6):
        month = add_months(m, -lag)
        for series, keys in ((cal, w["cities"]), (ref, BASKET)):
            if month not in series or series[month][0] > at:
                return {}
            if series[month][1].keys() != set(keys):
                raise ValueError("incomplete support panel")
    market = [
        sum(direction(change(ref, m, n, k)) for k in BASKET) / len(BASKET)
        for n in (1, 6)
    ]
    result = {}
    for k, c in w["cities"].items():
        local = [direction(change(cal, m, n, k)) for n in (1, 6)]
        s = c["forecast_sign"]["Z"]
        result[k] = predictors(c) + [s * v for v in (*local, *market)]
    return result


def predict(c: dict, x: list[float] | None, train: np.ndarray, stop: int) -> dict:
    months = len(np.unique(train[:, 0]))
    pct = {k: c["forecast_pct"][k] for k in "UQTDZ"}
    pct.update(dict.fromkeys(MODELS, pct["Z"]))
    weights = {}
    risk = None
    if months >= 36 and x is not None and c["forecast_sign"]["Z"]:
        prior = c["risk"]
        if not prior:
            raise ValueError("missing prior risk")
        risk = {"H": prior["B"], **{k: prior[k] for k in "CSF"}}
        times = np.exp2((train[:, 0] + 1 - stop) / 36)
        for key, ids in MODELS.items():
            coef = fit(train[:, 2:-1][:, ids], train[:, -1], times)
            weights[key] = coef.tolist()
            eta = float(coef @ np.array(x)[list(ids)])
            risk[key] = 1 / (1 + exp(-eta))
            if risk[key] > 0.5:
                pct[key] = -pct["Z"] / 2
    return {
        "ranks": {},
        "months": months,
        "flip": c["flip"],
        "features": x,
        "weights": weights,
        "risk": risk,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def roll(cal: Calendar, ref: Calendar, ws: list[dict]) -> list[dict]:
    prior: list[dict] = []
    data = []
    cursor = 0
    keys = list(ws[0]["cities"])
    for w in ws:
        if list(w["cities"]) != keys:
            raise ValueError("changed support panel")
        while cursor < len(prior) and ws[cursor]["target_month"] < w["reference_month"]:
            a = ws[cursor]
            if a["label_ready"] >= w["issued_on"]:
                raise ValueError("unpublished label")
            for j, k in enumerate(keys):
                c = a["cities"][k]
                z = c["forecast_sign"]["Z"]
                x = prior[cursor]["cities"][k]["features"]
                if z and x is not None:
                    data.append([cursor, j, *x, int(z != c["observed_sign"])])
            cursor += 1
        if w["train_end"] != (ws[cursor - 1]["target_month"] if cursor else None):
            raise ValueError("changed training clock")
        now = features(cal, ref, w)
        samples = np.array(data).reshape(-1, 10)
        cells = {
            k: predict(w["cities"][k], now.get(k), samples[samples[:, 1] != j], cursor)
            for j, k in enumerate(keys)
        }
        prior.append(
            {**{k: w[k] for k in DATES}, "train_end": w["train_end"], "cities": cells}
        )
    return prior
