"""Oracle feasibility, not a trainable choice of weights."""

from bisect import bisect_left
from fractions import Fraction
from itertools import combinations
from math import isfinite

import numpy as np

from .city_direction import direction
from .city_rolling import EPSILON_PP

ZERO, ONE = Fraction(0), Fraction(1)
HALF = Fraction(1, 2)


def crossing(market, local, sign):
    """Return a constant decision, or side and threshold of an open half-line."""
    if sign not in (-1, 1) or not all(map(isfinite, (market, local))):
        raise ValueError("invalid signal")
    left = 2 * sign * Fraction(market) + Fraction(EPSILON_PP)
    right = 2 * sign * Fraction(local) + Fraction(EPSILON_PP)
    if (left < 0) == (right < 0):
        return ("all" if left < 0 else "none"), None
    return ("left" if left < 0 else "right"), left / (left - right)


def collect(windows, stage, cities, reference):
    rows = []
    for w in windows:
        t = w["origin"]
        record = stage["forecasts"].get(t)
        if not record:
            continue
        scores = record["scores"]
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            sign = direction(n)
            if not sign:
                continue
            j = cities[k]
            m, v = scores["M"][j], scores["V"][j]
            side, cut = crossing(m, v, sign)
            for arm, x in zip("MSV", (ZERO, HALF, ONE), strict=True):
                active = (
                    side == "all"
                    or (side == "left" and x < cut)
                    or (side == "right" and x > cut)
                )
                if active != (direction(scores[arm][j]) == -sign):
                    raise ValueError("unmatched control decision")
            if side == "none":
                continue
            if direction(-n / 2) != -sign:
                raise ValueError("direction coverage changed")
            y = c["observed_pct"]
            gain = int(direction(y) == -sign) - int(direction(y) == sign)
            err = abs(Fraction(n) / 2 + Fraction(y)) - abs(Fraction(n) - Fraction(y))
            rows.append((side, cut, gain, err))
    if sum(len(w["cities"]) for w in windows) != reference["n"]:
        raise ValueError("unmatched denominator")
    return rows


def sweep(rows, grid):
    # Even positions are points, odd positions are the open intervals.
    length = 2 * len(grid) - 1
    diffs = np.zeros((length + 1, 2), dtype=np.int64)
    loss = [ZERO] * (length + 1)
    for side, cut, gain, err in rows:
        start, stop = 0, length
        if side != "all":
            pos = bisect_left(grid, cut)
            if pos >= len(grid) or grid[pos] != cut:
                raise ValueError("missing threshold")
            if side == "left":
                stop = 2 * pos
            elif side == "right":
                start = 2 * pos + 1
            else:
                raise ValueError("unexpected side")
        diffs[start] += (1, gain)
        diffs[stop] -= (1, gain)
        loss[start] += err
        loss[stop] -= err
    for i in range(1, length + 1):
        loss[i] += loss[i - 1]
    if loss[-1] or diffs.sum(axis=0).any():
        raise ValueError("unbalanced sweep")
    actions, net = diffs[:-1].cumsum(axis=0).T
    return actions, net, loss[:-1]


def intervals(mask, grid):
    changes = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    return [
        {
            "lo": str(grid[start // 2]),
            "hi": str(grid[stop // 2]),
            "include_lo": bool(start % 2 == 0),
            "include_hi": bool(stop % 2 == 1),
        }
        for start, stop in changes.reshape(-1, 2)
    ]


def feasible(masks, grid):
    if not masks:
        raise ValueError("no requirements")
    valid = np.logical_and.reduce(list(masks.values()))
    if valid.any():
        return {"ranges": intervals(valid, grid), "conflict": []}
    for size in range(1, len(masks) + 1):
        for keys in combinations(masks, size):
            if not np.logical_and.reduce([masks[k] for k in keys]).any():
                return {"ranges": [], "conflict": list(keys)}
    raise AssertionError("missing conflict")


def evaluate(panels):
    grid = sorted(
        {ZERO, HALF, ONE}
        | {
            cut
            for rows, _ in panels.values()
            for _, cut, _, _ in rows
            if cut is not None
        }
    )
    metrics, positive, accurate = {}, {}, {}
    for key, (rows, ref) in panels.items():
        actions, net, loss = sweep(rows, grid)
        for arm, x in zip("MSV", (ZERO, HALF, ONE), strict=True):
            i = 2 * grid.index(x)
            base = ref["pairs"][arm + "-N"]
            if (
                net[i] != base["net"]
                or abs(float(loss[i] / ref["n"]) - base["mae_delta_pp"]) > 1e-10
            ):
                raise ValueError("control contrast changed")
        positive[key] = net > 0
        accurate[key] = positive[key] & np.array([e <= 0 for e in loss])
        best = int(net.max())
        metrics[key] = {
            "max_net": best,
            "min_actions_at_max": int(actions[net == best].min()),
            "positive": intervals(positive[key], grid),
            "with_mae": intervals(accurate[key], grid),
        }
    scopes = {}
    for name, prefix, suffix in (
        ("primary", "primary/", ""),
        ("all_periods_only", "", "/all"),
        ("joint", "", ""),
    ):
        scopes[name] = {
            k: feasible(
                {
                    p: v
                    for p, v in cases.items()
                    if p.startswith(prefix) and p.endswith(suffix)
                },
                grid,
            )
            for k, cases in (("direction", positive), ("with_mae", accurate))
        }
    return {
        "grid_points": len(grid),
        "cells": 2 * len(grid) - 1,
        "metrics": metrics,
        "scopes": scopes,
    }
