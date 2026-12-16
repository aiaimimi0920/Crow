"""Separate the frequency of missed rises from ranking within negative calls."""

from bisect import bisect_left, bisect_right
from datetime import date
from math import exp, fsum, log, tanh
from statistics import mean

import numpy as np

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_resale_duel import fit
from .city_resale_flatfill import history
from .city_resale_yearmean import update
from .city_resale_zoneresidual import mature


def ranks(column):
    values = sorted(column)
    n = len(values)
    return [(bisect_left(values, v) + bisect_right(values, v) - n) / n for v in column]


def design(calls, paths):
    if calls.keys() != paths.keys() or any(len(p) != 27 for p in paths.values()):
        raise ValueError("incomplete ranking panel")
    down = sorted(k for k, v in calls.items() if v < 0)
    if len(down) < 4:
        return None
    n = len(calls)
    balance = [
        sum((v > 1000) - (v < 1000) for v in col) / n
        for col in zip(*paths.values(), strict=True)
    ]
    market = [
        1.0,
        len(down) / n,
        balance[-1],
        balance[-2],
        sum(p[-1] > p[-2] for p in paths.values()) / n,
        tanh(mean(calls[k] for k in down) / 2),
        tanh(mean(p[-1] - 1000 for p in paths.values()) / 5),
    ]
    local = []
    for k in down:
        p = paths[k]
        a, b, c = p[-3:]
        up = [max(0, x - 1000) for x in p[:-3]]
        rare = sum(v for i, v in enumerate(up) if balance[i] < 0)
        local.append([calls[k], c, a * b * c, 2 * c - a - b, sum(up), rare])
    columns = [ranks(col) for col in zip(*local, strict=True)]
    return market, dict(zip(down, zip(*columns, strict=True), strict=True))


def inputs(cal, w, m, pool):
    dates = [add_months(m, i) for i in range(-26, 1)]
    if dates[0] < min(cal):
        return None
    if any(str(cal[d][0]) > w["issued_on"] for d in dates):
        raise ValueError("future price")
    if not all(pool <= cal[d][1].keys() for d in dates):
        if dates[0] >= date(2013, 1, 1):
            raise ValueError("incomplete price history")
        return None
    paths = {k: [cal[d][1][k] for d in dates] for k in sorted(pool)}
    return design({k: w["cities"][k]["forecast_pct"]["J"] for k in paths}, paths)


def sigmoid(x):
    z = exp(-abs(x))
    return (1 if x >= 0 else z) / (1 + z)


def anchor(scores, share):
    if not scores or not 0 < share < 1:
        raise ValueError("invalid conditional share")
    center = log(share / (1 - share))
    lo, hi = center - max(scores), center - min(scores)
    for _ in range(56):
        mid = (lo + hi) / 2
        if fsum(sigmoid(x + mid) for x in scores) < share * len(scores):
            lo = mid
        else:
            hi = mid
    return [sigmoid(x + (lo + hi) / 2) for x in scores]


class Learner:
    def __init__(self, donors, targets):
        if not donors or not targets or donors & targets:
            raise ValueError("overlapping calibration groups")
        self.donors = donors
        self.dates = []
        self.market = []
        self.rates = []
        self.contrasts = []

    def learn(self, origin, point, labels):
        if point is None:
            return
        x, local = point
        if not local.keys() <= self.donors or local.keys() != labels.keys():
            raise ValueError("unexpected training cities")
        self.dates.append(origin)
        self.market.append(x)
        self.rates.append(sum(y > 0 for y in labels.values()) / len(labels))
        up = [local[k] for k in local if labels[k] > 0]
        down = [local[k] for k in local if labels[k] < 0]
        if up and down:
            diff = np.asarray(up)[:, None, :] - np.asarray(down)[None, :, :]
            self.contrasts.append(diff.reshape(-1, 6))

    def predict(self, point):
        trace = {
            "n": len(self.dates),
            "mixed": len(self.contrasts),
            "last": self.dates[-1] if self.dates else None,
        }
        if point is None or len(self.dates) < 24 or len(self.contrasts) < 12:
            return trace, {}
        x, rank = point
        if rank.keys() & self.donors:
            raise ValueError("donor in evaluation")
        a, y = np.array(self.market), np.array(self.rates)
        prior = np.zeros(7)
        prior[0] = -2
        b = fit(np.vstack((a, -a)), np.concatenate((y, 1 - y)), prior)
        weights = np.concatenate([np.full(len(t), 1 / len(t)) for t in self.contrasts])
        r = fit(np.vstack(self.contrasts), weights, np.zeros(6))
        rate = sigmoid(float(b @ x))
        base = mean(self.rates)
        scores = (np.asarray(list(rank.values())) @ r).tolist()
        trace.update(market=x, rate=rate, base=base, beta=b.tolist(), theta=r.tolist())
        columns = [
            anchor(scores, rate),
            [rate] * len(scores),
            anchor(scores, base),
            anchor([v[0] for v in rank.values()], rate),
            anchor([v[4] for v in rank.values()], rate),
        ]
        info = {}
        for i, (k, features) in enumerate(rank.items()):
            probs = [col[i] for col in columns]
            info[k] = {"p": probs, "score": scores[i], "x": features}
        return trace, info


def replay(g, cal, lag):
    groups = {k: set(v) for k, v in g["groups"].items()}
    pairs = {"joint": "market16", "market16": "donors"}
    fits = {k: Learner(groups[d], groups[k]) for k, d in pairs.items()}
    if (groups["joint"] | groups["market16"]) & set(HOLDOUT_CITIES):
        raise ValueError("reserved city")
    seq = g["windows"]
    points = []
    tape = []
    cursor = 19
    for i, w in enumerate(seq):
        m = history(cal, w, lag)[-1]
        point = {
            k: inputs(cal, w, m, groups[k]) if i >= 19 else None
            for k in ("joint", "market16", "donors")
        }
        points.append(point)
        while cursor < i and mature(
            seq[cursor], cal, m, date.fromisoformat(w["issued_on"])
        ):
            past = seq[cursor]
            for k, d in pairs.items():
                donor = points[cursor][d]
                if donor:
                    y = {u: past["cities"][u]["observed_sign"] for u in donor[1]}
                    fits[k].learn(past["origin"], donor, y)
            cursor += 1
        state = {}
        info = {}
        for k, model in fits.items():
            state[k], scores = model.predict(point[k])
            info.update(scores)
        cells = {}
        for u, c in w["cities"].items():
            row = info.get(u)
            flags = ""
            if row:
                flags = "".join(
                    a for a, p in zip("PABCD", row["p"], strict=True) if p > 0.5
                )
            cells[u] = {**update(c, flags), "rebound": row}
        tape.append({**w, "cities": cells, "split_fit": state})
    return tape
