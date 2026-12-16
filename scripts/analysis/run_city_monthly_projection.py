"""Cross-city local projections versus iterated monthly paths, excluding bridge months."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import expm1, log
from statistics import mean

import numpy as np

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_barometer import BASKET
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_five_panels import load_inputs
from .city_reversal_metrics import paired

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_MONTHLY_PROJECTION_PROTOCOL_20261213.md"
PROTOCOL_SHA = "885684d50ae8a3d0deb2098d915e3edcd4cc7521648c348826154426bd304eea"
FIRST = date(2013, 1, 1)
LAGS = ((0, 1), (1, 3), (3, 6), (6, 12))


def rate(index: float) -> float:
    return 100 * log(index / 100)


def features(x: np.ndarray) -> np.ndarray:
    return np.stack(
        [x[..., -b : x.shape[-1] - a].mean(axis=-1) for a, b in LAGS], axis=-1
    )


def ridge(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    # Rows are months x cities; give each month one unit of total weight.
    n, c = y.shape
    data = x.reshape(n * c, 4)
    scale = np.sqrt(np.mean(data**2, axis=0))
    scale[scale == 0] = 1
    z = data / scale
    return np.linalg.solve(z.T @ z + 12 * c * np.eye(4), z.T @ y.ravel()) / scale


def coefficients(series: np.ndarray, horizon: int) -> np.ndarray:
    x = features(np.lib.stride_tricks.sliding_window_view(series, 12, axis=0))
    return np.stack([ridge(x[:-h], series[11 + h :]) for h in range(1, horizon + 1)])


def fit(ref: Calendar, m: date, gap: int, at: date) -> dict | None:
    horizon = gap + 6
    n = (m.year - FIRST.year) * 12 + m.month - FIRST.month
    if n - 11 - horizon < 36:
        return None
    months = [add_months(FIRST, i) for i in range(n + 1)]
    for month in months:
        published = ref[month][0]
        if (
            published > at
            or published.replace(day=1) != add_months(month, 1)
            or published.day <= 12
        ):
            raise ValueError("unavailable reference return")
    raw = np.array([[rate(ref[j][1][k]) for k in BASKET] for j in months])
    common = raw.mean(axis=1, keepdims=True)
    return {
        "end": str(months[-2]),
        "ready": str(ref[months[-2]][0]),
        "counts": [n - 11 - h for h in range(1, horizon + 1)],
        "market": coefficients(common[:-1], horizon).tolist(),
        "local": coefficients((raw - common)[:-1], horizon).tolist(),
        "context": common[-12:, 0].tolist(),
    }


def paths(series: np.ndarray, weights: np.ndarray) -> np.ndarray:
    # Last dimension is chronological, first dimension counts cities.
    direct = features(series) @ weights.T
    state = series.copy()
    for _ in weights:
        step = features(state) @ weights[0]
        state = np.column_stack([state, step])
    return np.stack([direct, state[:, -len(weights) :]], axis=1)


def decide(f: dict, path: np.ndarray | None) -> dict:
    if path is None:
        return forecast(f, (False, False, False), projection=None)
    s = direction(f["B"])
    a, b = [all(direction(float(v)) * s < 0 for v in row) for row in path]
    return forecast(f, (a and b, a, b), projection=path.tolist())


def project(cal: Calendar, w: dict, model: dict | None) -> dict:
    if model is None:
        return {k: decide(c["forecast_pct"], None) for k, c in w["cities"].items()}
    m = date.fromisoformat(w["reference_month"] + "-01")
    months = [add_months(m, i) for i in range(-11, 1)]
    if model["ready"] > w["issued_on"] or any(
        str(cal[j][0]) > w["issued_on"] for j in months
    ):
        raise ValueError("unavailable projection input")
    common = np.array([model["context"]])
    own = np.array([[rate(cal[j][1][k]) for j in months] for k in w["cities"]])
    monthly = paths(common, np.array(model["market"])) + paths(
        own - common, np.array(model["local"])
    )
    return {
        k: decide(c["forecast_pct"], p[:, -6:])
        for (k, c), p in zip(w["cities"].items(), monthly, strict=True)
    }


def evaluate(rows: list[dict]) -> dict:
    cs = [c for w in rows for c in w["cities"].values() if c["projection"] is not None]
    misses = [c for c in cs if c["forecast_sign"]["X"] < 0 < c["observed_sign"]]
    raw = {}
    for i, k in enumerate(("direct", "iterated", "peer")):
        values = [
            100 * expm1(sum(c["projection"][i]) / 100)
            if i < 2
            else c["forecast_pct"]["X"]
            for c in cs
        ]
        raw[k] = {
            "hits": sum(
                direction(v) == c["observed_sign"]
                for v, c in zip(values, cs, strict=True)
            ),
            "mae_pp": mean(
                abs(v - c["observed_pct"]) for v, c in zip(values, cs, strict=True)
            ),
        }
    return {
        "n": len(cs),
        "missed": len(misses),
        "recovered": {k: sum(c["forecast_sign"][k] > 0 for c in misses) for k in "BMN"},
        "changes": {k: paired(cs, k, "X") for k in "BMN"},
        "raw": raw,
    }


def spaced(rows: list[dict]) -> dict:
    skip: dict[str, int] = {}
    events = []
    for i, w in enumerate(rows):
        for k, c in w["cities"].items():
            if (
                i >= skip.get(k, 0)
                and c["forecast_sign"]["B"] != c["forecast_sign"]["X"]
            ):
                skip[k] = i + 6
                events.append(c)
    return paired(events, "B", "X")


def focus(ws: list[dict]) -> dict:
    return {
        "active": evaluate(ws),
        "weak_market": evaluate(ws[-52:-4]),
        "last_five": evaluate(ws[-5:]),
        "earlier": evaluate(ws[:-5]),
        "spaced": spaced(ws),
    }


def build() -> dict:
    _, ref, *_ = load_inputs()
    fits: dict[str, dict | None] = {}

    def rule(cal: Calendar, w: dict, _data: dict) -> dict:
        at = date.fromisoformat(w["issued_on"])
        origin = date.fromisoformat(w["origin"])
        m = date.fromisoformat(w["reference_month"] + "-01")
        gap = 2 if origin == at else 1
        if (
            origin.day != 12
            or add_months(m, gap) != origin.replace(day=1)
            or (gap == 1 and m >= FIRST and ref[m][0] != at)
        ):
            raise ValueError("misaligned path clock")
        key = w["reference_month"] + "/" + str(gap)
        if key not in fits:
            fits[key] = fit(ref, m, gap, at)
        return project(cal, w, fits[key])

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_monthly_projection", rule, focus)
    checks = doc["checks"]
    group = doc["joint"]["initial"]["focus"]
    checks["before_last_five"] = group["earlier"]["changes"]["B"]["net"] > 0
    checks["spaced"] = group["spaced"]["net"] > 0
    return {**doc, "fits": fits, "passed": all(checks.values())}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    raw = (
        json.dumps(build(), ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
