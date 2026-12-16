"""Separate changes in the market tape from changes in the rolling fit."""

from __future__ import annotations

from datetime import date
from math import exp

import numpy as np

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from . import city_fold_calibration as fold
from .city_conditional import aggregate, features, logistic
from .city_direction import direction
from .city_fold_harness import project
from .city_relative import GAP, MIN_MONTHS
from .city_spread import SCALE, centered, returns

ARMS = "NBDLFCH"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in "DLFC")


def sample(cal, keys, m, gap, at):
    origin = add_months(m, gap)
    issue = origin.replace(day=12) if gap == 2 else cal[m][0]
    end = add_months(origin, 6)
    ready = max(cal[add_months(end, -i)][0] for i in range(6))
    if issue.replace(day=1) != origin or not issue < ready < at:
        raise ValueError("misaligned or immature market sample")
    rows = features(cal, m, issue, keys)
    x = np.stack([aggregate(np.delete(rows, i, axis=0)) for i in range(len(keys))])
    payoff = returns(cal, end, at, 6, keys)
    delta = centered(payoff)
    y = [direction((payoff[k] - delta[k]) / SCALE) for k in keys]
    return np.column_stack((x, y))


def alerts(current, past):
    a, b, c = [direction(p - 0.5) if p is not None else 0 for p in current]
    prior, older = [direction(p - 0.5) if p is not None else 0 for p in past]
    return {
        "B": a if b == c == -a else 0,
        "L": a if b == -a else 0,
        "F": a if prior == older == -a else 0,
        "C": a,
    }


def signals(stage, windows, book, cities, targets):
    keys = tuple(sorted(cities))
    if len(set(keys)) != 16 or set(keys) & (set(targets) | set(HOLDOUT_CITIES)):
        raise ValueError("invalid market basket")
    cal = {
        m: (
            date.fromisoformat(r["public_by_day"]),
            {k: r["ticks"][k][0] / 10 for k in keys},
        )
        for m, r in book.items()
    }
    gap = GAP[stage]
    start = add_months(min(cal), 5)
    history, path = [], {}
    issued = {}
    last = date.min
    for w in windows:
        m = date.fromisoformat(w["reference_month"] + "-01")
        at = date.fromisoformat(w["issued_on"])
        if at <= last or add_months(at.replace(day=1), -gap) != m:
            raise ValueError("market clock drift")
        last = at
        while add_months(start, gap + 6) < m:
            history.append(sample(cal, keys, start, gap, at))
            start = add_months(start, 1)
        p = [None] * 3
        if len(history) >= MIN_MONTHS:
            rows = np.vstack(history)
            beta = logistic(rows[:, :4], rows[:, 4])
            for i in range(3):
                data = features(cal, add_months(m, -i), at, keys)
                p[i] = 1 / (1 + exp(-float(aggregate(data) @ beta)))
        past = [issued.get(add_months(m, -i)) for i in (1, 2)]
        issued[m] = p[0]
        path[w["origin"]] = {
            "mature": len(history),
            "fixed": p,
            "prior": past,
            "alerts": alerts(p, past),
        }
    return path


def forecast(n, h, layer, signal):
    calls = dict.fromkeys(ARMS, n)
    calls["H"] = h
    s = direction(n)
    if direction(h) != s:
        raise ValueError("amplitude changes direction")
    if s:
        for a in "BDLFC":
            vote = signal["B" if a == "D" else a]
            if vote == -s and (a == "D" or layer % 2 == 0):
                calls[a] = -n / 2
    return calls


def replay(windows, clock, book, ids, train):
    cal, path = book
    rows = fold.replay(windows, clock, cal, ids, train)
    for w in rows:
        signal = path[w["origin"]]["alerts"]
        for k, c in w["cities"].items():
            f = c["fold"]
            p = c["forecast_pct"]
            layer = f["layer"] if f else None
            calls = forecast(p["N"], p["H"], layer, signal)
            w["cities"][k] = {**project(c, calls), "turn": signal["B"]}
    return rows


def audit(rows):
    events = {}
    for w in rows:
        cs = list(w["cities"].values())
        turn = cs[0].get("turn")
        if not turn:
            continue

        events[w["origin"]] = {
            "turn": turn,
            "original": direction(sum(c["forecast_sign"]["N"] for c in cs)),
            "actual": direction(sum(c["observed_sign"] for c in cs)),
            "absorbed": sum(
                c["forecast_sign"]["N"] == turn and c["fold"]["layer"] % 2 == 1
                for c in cs
            ),
            "changed": sum(
                c["forecast_sign"]["N"] != c["forecast_sign"]["B"] for c in cs
            ),
            "net": sum(
                int(c["forecast_sign"]["B"] == c["observed_sign"])
                - int(c["forecast_sign"]["N"] == c["observed_sign"])
                for c in cs
            ),
        }
    return {
        "alerts": events,
        "opposed": sum(e["original"] == -e["turn"] for e in events.values()),
        "absorbed": sum(e["absorbed"] for e in events.values()),
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "LFC":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    panels = [
        z[p] for z in (*stats.values(), *transfer.values()) for p in ("all", "recent")
    ]
    amplitude = all(r["pairs"]["H-N"]["mae_delta_pp"] < 0 for r in panels) and all(
        z["H-N"]["mae_delta_pp"][1] < 0 for z in g["intervals"].values()
    )
    return {"amplitude_passed": amplitude}
