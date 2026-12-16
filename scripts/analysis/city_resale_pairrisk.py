"""Learn persistent six-month misses using two adjacent targets with a shared cutoff."""

from collections import deque
from datetime import date
from math import prod, tanh
from statistics import mean

import numpy as np

from src.analysis.six_month.contracts import add_months

from . import city_resale_rolloff as trend
from . import city_resale_twinyear as yearly
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_erroranalog import membership
from .city_resale_stockflow import capture

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS
FULL = "BACYPR"


def features(d, local, new, market):
    s = direction(d)
    x = [
        1,
        s,
        tanh(abs(d)),
        tanh(s * (local[-1] - 1000) / 5),
        s * market[0],
        s * market[1],
    ]
    for seq in (local, new):
        a, b = mean(seq[:3]) - 1000, mean(seq[3:]) - 1000
        x.extend(tanh(s * v / 5) for v in (b, a, b - a, seq[-1] - seq[2]))
    x.append(tanh(s * (mean(local[3:]) - market[2]) / 5))
    return x


def targets(seq, s, stage):
    if len(seq) != 7 or not s:
        raise ValueError("invalid paired outcome")
    horizons = (seq[:-1], seq[1:])
    early, late = [int((prod(q) - 10**18) * s < 0) for q in horizons]
    a, c = (early, late) if stage == "revision" else (late, early)
    sure = all(s * (prod(2 * x + s for x in q) - 2000**6) < 0 for q in horizons)
    return [a * c, a, c, (a + c) / 2, max(a, c), int(sure)]


def mature(cal, m, now, at):
    end = add_months(m, 8)
    if end >= now:
        return False
    if any(cal[add_months(m, i)]["public_by_day"] >= at for i in range(2, 9)):
        raise ValueError("paired target not public")
    return True


class Fit:
    def __init__(self):
        self.n = 0
        self.xx = 6 * np.eye(15)
        self.xx[0, 0] = 0
        self.xy = np.zeros((15, len(FULL)))

    def update(self, pairs):
        if not pairs:
            return
        x, y = map(np.asarray, zip(*pairs, strict=True))
        self.xx += x.T @ x / len(pairs)
        self.xy += x.T @ y / len(pairs)
        self.n += 1

    def model(self):
        if self.n < 36:
            return None
        full = np.linalg.solve(self.xx, self.xy)
        base = np.linalg.solve(self.xx[:6, :6], self.xy[:6, 0])
        return np.column_stack((full, np.pad(base, (0, 9))))


def market_at(cal, m, at):
    a = [prices(cal, m, k, 3, at) for k in cal[m]["ticks"]]
    return (
        mean(direction(v[-1] - 1000) for v in a),
        mean(direction(prod(v) - 10**9) for v in a),
        mean(map(mean, a)),
    )


def replay(windows, clock, book, ids, train):
    data, (pair, peers) = book
    cal, new = pair
    if ids.keys() & peers[min(peers)]["ticks"].keys():
        raise ValueError("overlapping groups")
    pools = membership(ids, train)
    fits = {g: Fit() for g in pools}
    waiting = deque()
    out = []
    for w in trend.replay(windows, clock, (data, pair), ids, train):
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        if add_months(m, -5) < min(cal):
            out.append(
                {
                    "origin": t,
                    "cities": {k: cell(c, info, None) for k, c in w["cities"].items()},
                }
            )
            continue
        while waiting and mature(cal, waiting[0][0], m, at):
            old, features_by_city = waiting.popleft()
            batch = {
                k: (x, targets(prices(cal, add_months(old, 8), k, 7), x[1], data[0]))
                for k, x in features_by_city.items()
                if ids[k] in train
            }
            for g, pool in pools.items():
                fits[g].update([z for k, z in batch.items() if k in pool])
        models = {g: f.model() for g, f in fits.items()}
        market = market_at(peers, m, at)
        xs = {}
        cs = {}
        for k, c in w["cities"].items():
            score = None
            if c["forecast_sign"]["B"]:
                xs[k] = features(
                    c["forecast_pct"]["B"],
                    prices(cal, m, k, 6, at),
                    prices(new, m, k, 6, at),
                    market,
                )
                beta = models[ids[k]]
                if beta is not None:
                    score = dict(
                        zip(
                            FULL + "H",
                            np.clip(xs[k] @ beta, 0, 1).tolist(),
                            strict=True,
                        )
                    )
            cs[k] = cell(c, info, score)
        waiting.append((m, xs))
        out.append({"origin": t, "cities": cs})
    # Outcome fields are appended only after all forecasts are frozen.
    for w in out:
        end = add_months(
            date.fromisoformat(clock[w["origin"]]["reference_month"] + "-01"), 8
        )
        if end > max(cal):
            continue
        for k, c in w["cities"].items():
            if c["risk"]:
                both, actual, *_ = targets(
                    prices(cal, end, k, 7), c["forecast_sign"]["D"], data[0]
                )
                if actual != int(c["forecast_sign"]["D"] * c["observed_sign"] < 0):
                    raise ValueError("unmatched target")
                c["truth"] = (both, actual)
    return out


def cell(c, info, score):
    f = c["forecast_pct"]
    d = f["B"]
    p = dict.fromkeys(ARMS, d)
    p.update(N=f["N"])
    if score:
        p.update({k: -d / 2 for k, v in score.items() if v > 0.5})
    return {**project(c, p), "year_end": info["reference_month"], "risk": score}


def audit(rows):
    scored = []
    selected = {k: [0, 0] for k in "BAHD"}
    budget = 0
    for w in rows:
        for s in (-1, 1):
            cs = {
                k: c
                for k, c in w["cities"].items()
                if c.get("truth") and c["forecast_sign"]["D"] == s
            }
            scored.extend(cs.values())
            budget += len(cs) // 4
            for arm, v in selected.items():
                scores = {
                    k: -abs(c["forecast_pct"]["D"]) if arm == "D" else c["risk"][arm]
                    for k, c in cs.items()
                }
                for i in (0, 1):
                    v[i] += capture(scores, {k for k, c in cs.items() if c["truth"][i]})
    brier = {
        a: [mean((c["risk"][a] - c["truth"][i]) ** 2 for c in scored) for i in (0, 1)]
        for a in "BAH"
    }
    return {
        **yearly.audit(rows),
        "risk": {
            "n": len(scored),
            "events": [sum(c["truth"][i] for c in scored) for i in (0, 1)],
            "brier": brier,
            "budget": budget,
            "found": {a: list(map(str, v)) for a, v in selected.items()},
        },
    }


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        diff = g["all"]["pairs"]["B-A"]
        checks[name + "_vs_single"] = diff["net"] > 0 and diff["mae_delta_pp"] <= 0
    return {}
