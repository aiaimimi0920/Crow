"""Bound latent month changes under a shared path of published rounded indices."""

from __future__ import annotations

from collections import Counter
from datetime import date
from math import expm1, prod

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project

ARMS = "NBDQS"
PAIRS = ("B-N", "D-N", "Q-N", "S-N", "B-D", "B-Q", "B-S")
TOL = 1e-12


def bounds(ticks):
    """Shortest paths bound log price differences in both directions."""
    if ticks.ndim != 3 or ticks.shape[1:] != (24, 2) or not np.all(ticks > 0):
        raise ValueError("expected 24 monthly and annual index pairs")
    dist = np.full((len(ticks), 25, 25), np.inf)
    ix = np.arange(25)
    dist[:, ix, ix] = 0
    for col, lag in enumerate((1, 12)):
        j = ix[lag:]
        ratios = ticks[:, j - 1, col]
        dist[:, j - lag, j] = np.log((ratios + 0.5) / 1000)
        dist[:, j, j - lag] = -np.log((ratios - 0.5) / 1000)
    for k in range(25):
        np.minimum(dist, dist[:, :, k, None] + dist[:, None, k, :], out=dist)
    out = []
    for matrix in dist:
        if np.min(matrix.diagonal()) < -TOL:
            out.append(None)
        else:
            out.append(
                {
                    lag: (float(-matrix[24, 24 - lag]), float(matrix[24 - lag, 24]))
                    for lag in (1, 3, 6)
                }
            )
    return out


def resolve(cal, end, day, keys):
    months = [add_months(end, i) for i in range(-23, 1)]
    if months[0] < min(cal):
        return {k: "short" for k in keys}
    if any(cal[m]["public_by_day"] > day for m in months):
        raise ValueError("unpublished price grid")
    # The 52-city source also carries an optional fixed-base index.
    ticks = np.array([[cal[m]["ticks"][k][:2] for m in months] for k in keys])
    result = {}
    for k, book, data in zip(keys, bounds(ticks), ticks, strict=True):
        if book is None:
            result[k] = "incompatible"
            continue
        direct = {}
        for lag in (1, 3, 6):
            values = [int(v) for v in data[-lag:, 0]]
            direct[lag] = tuple(
                prod(2 * v + side for v in values) / 2000**lag - 1 for side in (-1, 1)
            )
        result[k] = {
            "direct": direct,
            "joint": {
                lag: tuple(expm1(q) for q in limits) for lag, limits in book.items()
            },
            "flat": bool(data[-1, 0] == 1000),
            "annual": int(data[-1, 1]) - int(data[-2, 1]),
        }
    return result


def side(interval):
    lo, hi = interval
    return int(lo > TOL) - int(hi < -TOL)


def calls(n, state):
    p = dict.fromkeys(ARMS, n)
    flags = {}
    s = direction(n)
    if isinstance(state, dict) and s:
        if state["flat"]:
            flags["B"] = side(state["joint"][1]) * s
            flags["D"] = direction(state["annual"]) * s
        if not side(state["direct"][3]):
            flags["Q"] = side(state["joint"][3]) * s
        for arm, value in flags.items():
            if value < 0:
                p[arm] = -n / 2
        if flags.get("B") == flags.get("Q") == -1:
            p["S"] = -n / 2
    return p, flags


def replay(windows, clock, cal, ids, train):
    out = []
    for w in windows:
        t = w["origin"]
        info = clock[t]
        keys = list(w["cities"])
        end = date.fromisoformat(info["reference_month"] + "-01")
        state = resolve(cal, end, info["issued_on"], keys)
        cells = {}
        for k, c in w["cities"].items():
            p, flags = calls(c["forecast_pct"]["N"], state[k])
            cells[k] = {
                **project(c, p),
                "flags": flags,
                "status": state[k] if isinstance(state[k], str) else "compatible",
            }
        out.append({"origin": t, "cities": cells})
    # Outcome diagnostics never enter the signal pass.
    for w in out:
        info = clock[w["origin"]]
        end = date.fromisoformat(info["target_month"] + "-01")
        truth = resolve(cal, end, info["label_ready"], list(w["cities"]))
        for k, c in w["cities"].items():
            c["outcome"] = truth[k]
    return out


def audit(rows):
    counts = Counter()
    examples = []
    for w in rows:
        for k, c in w["cities"].items():
            if "flags" not in c:
                counts["earlier"] += 1
                continue
            counts["input_" + c["status"]] += 1
            for arm, v in c["flags"].items():
                counts[
                    arm + ("_against" if v < 0 else "_agree" if v > 0 else "_unknown")
                ] += 1
            y = c["outcome"]
            if isinstance(y, str):
                counts["label_" + y] += 1
                continue
            counts["label_compatible"] += 1
            simple = y["direct"][6]
            tight = y["joint"][6]
            if not side(simple):
                counts["ambiguous"] += 1
                s = side(tight)
                if s:
                    counts["resolved"] += 1
                    counts["opposite"] += int(s * c["observed_sign"] < 0)
                    counts["original_flat"] += int(not c["observed_sign"])
                    counts["aligned"] += int(s == c["forecast_sign"]["N"])
            if (w["origin"][:7], k) in (("2020-09", "天津"), ("2020-11", "济南")):
                examples.append(
                    {
                        "origin": w["origin"],
                        "city": k,
                        "observed": c["observed_pct"],
                        "direct_pct": [100 * q for q in simple],
                        "joint_pct": [100 * q for q in tight],
                    }
                )
    return {"counts": dict(counts), "examples": examples}


def extra_checks(stats, transfer, checks):
    for arm in "QS":
        checks["beat_" + arm] = stats["joint"]["all"]["pairs"]["B-" + arm]["net"] > 0
    return {}
