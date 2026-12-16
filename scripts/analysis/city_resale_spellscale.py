"""Estimate a bounded magnitude adjustment without turning repeated votes into new signals."""

from collections import defaultdict
from statistics import median

import numpy as np

from .city_direction import direction
from .city_fold_harness import project
from .city_resale_identity import histories
from .city_resale_modelclash import align
from .city_resale_spellmatch import paths

ARMS = "PSERV"
PAIRS = tuple(a + "-L" for a in ARMS) + tuple("P-" + a for a in "BNJK") + ("L-N",)


def nearest(history, vec):
    if history is None:
        return None
    days, xs, values = history
    distances = np.abs(xs - vec).sum(axis=1)
    best = np.full(days.max() + 1, np.iinfo(np.int64).max, dtype=np.int64)
    np.minimum.at(best, days, distances)
    chosen = []
    for j in np.lexsort((-np.arange(len(best)), best)):
        if best[j] == np.iinfo(np.int64).max:
            break
        if all(abs(i - j) >= 6 for i in chosen):
            chosen.append(int(j))
        if len(chosen) == 5:
            break
    if len(chosen) != 5:
        return None
    votes = [
        np.median(values[(days == j) & (distances == best[j])], axis=0) for j in chosen
    ]
    return tuple(float(median(col)) for col in zip(*votes, strict=True))


def adjust(f, estimate):
    out = dict.fromkeys(ARMS, f)
    if estimate is None:
        return out
    residual, level = estimate
    a = direction(f)
    if not a:
        raise ValueError("unexpected flat call")
    size = abs(f)

    def limit(v):
        return a * min(1.5 * size, max(0.5 * size, v))

    raw = size + residual / 2
    out["P"] = limit(raw)
    out["S"] = limit(min(raw, size))
    out["E"] = limit(max(raw, size))
    out["V"] = limit((level + size) / 2)
    if direction(raw):
        out["R"] = a * raw
    return out


def prepare(c, estimate):
    f = c["forecast_pct"]
    return {
        **project(c, {**{k: f[k] for k in "LBNJK"}, **adjust(f["L"], estimate)}),
        "scale": estimate,
    }


def select(samples, group):
    visible = [(j, x, y) for g, j, x, y in samples if g != group]
    if len(visible) < 5:
        return None
    return tuple(np.asarray(col) for col in zip(*visible, strict=True))


def replay(rows, cal, ids, train):
    states = paths(rows, cal)
    seq = []
    history = defaultdict(list)
    cursor = 0
    for i, (w, stop) in enumerate(zip(rows, histories(rows), strict=True)):
        while cursor < stop:
            for k, (a, x) in states[cursor].items():
                if ids[k] not in train:
                    continue
                c = rows[cursor]["cities"][k]
                level = a * c["observed_pct"]
                residual = level - abs(c["forecast_pct"]["L"])
                history[a].append((ids[k], cursor, x, (residual, level)))
            cursor += 1
        cache = {}
        cells = {}
        for k, c in w["cities"].items():
            estimate = None
            if k in states[i]:
                a, x = states[i][k]
                g = ids[k]
                if (g, a) not in cache:
                    cache[g, a] = select(history[a], g)
                estimate = nearest(cache[g, a], x)
            cells[k] = prepare(c, estimate)
        seq.append({**w, "cities": cells})
    return seq


def subset(rows, index):
    seq = []
    for w in rows:
        t = w["origin"]
        if t < min(index):
            cells = {k: prepare(c, None) for k, c in w["cities"].items()}
        else:
            align(w, index[t])
            cells = {k: index[t]["cities"][k] for k in w["cities"]}
            if any(
                cells[k]["forecast_pct"]["L"] != v["forecast_pct"]["L"]
                for k, v in w["cities"].items()
            ):
                raise ValueError("unmatched forecasts")
        seq.append({**w, "cities": cells})
    return seq


def stress(seq):
    yearly = defaultdict(float)
    sides = defaultdict(float)
    phases = [0.0] * 6
    outside = 0.0
    others = 0.0
    for w in seq:
        t = w["origin"]
        for k, c in w["cities"].items():
            y = c["observed_pct"]
            f = c["forecast_pct"]
            gap = abs(f["P"] - y) - abs(f["L"] - y)
            yearly[t[:4]] += gap
            sides[c["observed_sign"]] += gap
            phases[(int(t[5:7]) - 1) % 6] += gap
            if k not in ("北京", "深圳"):
                others += gap
            if not ("2024-09" <= t < "2024-11" or "2025-12" <= t < "2026-05"):
                outside += gap
    return {
        "drop_two": sum(sorted(yearly.values())[2:]),
        "outside": outside,
        "without_bj_sz": others,
        "phases": phases,
        "by_truth": dict(sides),
    }
