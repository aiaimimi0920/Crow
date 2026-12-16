"""Calibrate prequential scores from the training pool, never in-sample fits."""

from bisect import bisect_right
from collections import Counter, deque
from datetime import date
from fractions import Fraction
from itertools import groupby
from math import lcm
from statistics import mean

import numpy as np

from src.analysis.six_month.contracts import add_months

from . import city_resale_pairrisk as prior
from . import city_resale_rolloff as trend
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_pmi_once import prices

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS
extra_checks = yearly.extra_checks


def curve(points, index):
    # All rows in one month have the same weight. Use integral mass for exact ties.
    stack = []
    offset = 0
    for _, ties in groupby(points, key=lambda r: r[0]):
        start = offset
        hits = n = 0
        for _, _, weight, y in ties:
            hits += weight * y[index]
            n += weight
            offset += 1
        while stack:
            a, b, c = stack[-1]
            if b * n < hits * c:
                break
            stack.pop()
            start = a
            hits += b
            n += c
        stack.append((start, hits, n))
    cuts = []
    values = []
    for j, (start, hits, n) in enumerate(stack):
        end = stack[j + 1][0] if j + 1 < len(stack) else len(points)
        margins = Counter()
        for _, t, w, y in points[start:end]:
            margins[t] += w * (2 * y[index] - 1)
        cuts.append(points[start][0])
        values.append(
            (hits / n, 2 * hits - n > max(0, max(margins.values())), len(margins))
        )
    return cuts, values


def lookup(model, score):
    cuts, values = model
    return values[max(0, bisect_right(cuts, score) - 1)]


class Archive:
    def __init__(self):
        self.fit = prior.Fit()
        self.logs = []
        self.top = []

    def accept(self, old):
        if not old:
            return
        self.fit.update([(x, y) for x, y, _ in old])
        if old[0][2] is None:
            return
        scores = {i: q for i, (_, _, q) in enumerate(old)}
        self.logs.append([(q, y[:2]) for _, y, q in old])
        positive = {i for i, (_, y, _) in enumerate(old) if y[0]}
        n = len(scores) // 4
        if n:
            self.top.append(prior.capture(scores, positive) / n)

    def calibrate(self):
        if len(self.logs) < 24:
            return None
        mass = lcm(*map(len, self.logs))
        points = sorted(
            (q, t, mass // len(batch), y)
            for t, batch in enumerate(self.logs)
            for q, y in batch
        )
        return curve(points, 0), curve(points, 1), mean(self.top)


def actions(q, peers, models):
    a = round(q, 9)
    votes = sum(int(a > v) + int(a >= v) for v in peers)
    rank = 2 * votes > 3 * len(peers)
    high = sum(v > a for v in peers) < (len(peers) + 1) // 4
    both, actual, top = models
    b, safe, n = lookup(both, a)
    c, ok, m = lookup(actual, a)
    return {
        "B": safe,
        "A": b > 0.5,
        "Y": ok,
        "P": c > 0.5,
        "R": rank,
        "H": high and top > Fraction(1, 2),
    }, (q, b, c, n, m)


def advance(history, waiting, cal, m, at, stage):
    while waiting and prior.mature(cal, waiting[0][0], m, at):
        old, batch = waiting.popleft()
        for g, items in batch.items():
            ready = []
            for k, x, score in items:
                seq = prices(cal, add_months(old, 8), k, 7)
                ready.append((x, prior.targets(seq, x[1], stage), score))
            history[g].accept(ready)


def score(xs, history, pools):
    saved = {}
    predictions = {}
    for g, archive in history.items():
        fit = archive.fit.model()
        risks = (
            {}
            if fit is None
            else {k: float(np.clip(x @ fit[:, -1], 0, 1)) for k, x in xs.items()}
        )
        saved[g] = [
            (k, x, round(risks[k], 9) if k in risks else None)
            for k, x in xs.items()
            if k in pools[g]
        ]
        predictions[g] = (risks, [q for _, _, q in saved[g]], archive.calibrate())
    return saved, predictions


def replay(windows, clock, book, ids, train):
    data, (pair, peers) = book
    cal, new = pair
    if ids.keys() & peers[min(peers)]["ticks"].keys():
        raise ValueError("overlapping groups")
    pools = prior.membership(ids, train)
    history = {g: Archive() for g in pools}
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
                    "cities": {
                        k: prior.cell(c, info, None) for k, c in w["cities"].items()
                    },
                }
            )
            continue
        advance(history, waiting, cal, m, at, data[0])
        market = prior.market_at(peers, m, at)
        xs = {
            k: prior.features(
                c["forecast_pct"]["B"],
                prices(cal, m, k, 6, at),
                prices(new, m, k, 6, at),
                market,
            )
            for k, c in w["cities"].items()
            if c["forecast_sign"]["B"]
        }
        saved, predictions = score(xs, history, pools)
        waiting.append((m, saved))
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            d = f["B"]
            p = dict.fromkeys(ARMS, d)
            p.update(N=f["N"])
            risks, others, models = predictions[ids[k]]
            detail = None
            if k in risks:
                q = risks[k]
                if q > 0.5:
                    p["C"] = -d / 2
                if models and others:
                    choices, detail = actions(q, others, models)
                    p.update({a: -d / 2 for a, flag in choices.items() if flag})
            cells[k] = {
                **project(c, p),
                "year_end": info["reference_month"],
                "detail": detail,
            }
        out.append({"origin": t, "cities": cells})
    for w in out:
        end = add_months(
            date.fromisoformat(clock[w["origin"]]["reference_month"] + "-01"), 8
        )
        if end <= max(cal):
            for k, c in w["cities"].items():
                if c.get("detail"):
                    c["truth"] = prior.targets(
                        prices(cal, end, k, 7), c["forecast_sign"]["D"], data[0]
                    )[:2]
    return out


def audit(rows):
    cs = [c for w in rows for c in w["cities"].values() if c.get("truth")]
    summary = {}
    for name, i, j in [
        ("raw", 0, 0),
        ("both", 1, 0),
        ("actual", 2, 1),
        ("raw_actual", 0, 1),
    ]:
        high = [c for c in cs if c["detail"][i] > 0.5]
        summary[name] = {
            "n": len(cs),
            "sum": sum(c["detail"][i] for c in cs),
            "events": sum(c["truth"][j] for c in cs),
            "brier": mean((c["detail"][i] - c["truth"][j]) ** 2 for c in cs),
            "high": len(high),
            "correct_flags": sum(c["truth"][j] for c in high),
            "single_month": sum(c["detail"][3 + j] == 1 for c in high) if i else None,
        }
    return {**yearly.audit(rows), "reliability": summary}
