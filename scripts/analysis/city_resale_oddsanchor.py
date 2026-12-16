"""Translate a frozen pairwise score to an absolute decision using only current calls."""

from collections import defaultdict
from math import exp, fsum, log
from statistics import mean

from . import city_resale_rolloff as trend
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_ceiling import band
from .city_resale_duel import vector
from .city_reversal_metrics import paired

ARMS = "NBDALRCF"
PAIRS = (
    tuple(a + "-N" for a in ARMS[1:])
    + tuple("B-" + a for a in ARMS[2:])
    + tuple(a + "-D" for a in ARMS[3:])
)
EPS = 1e-8


def sigmoid(v):
    a = exp(-abs(v))
    return (1 if v >= 0 else a) / (1 + a)


def shift(scores, up, smooth):
    n = len(scores)
    target = (up + smooth) / (n + 2 * smooth)
    if target in (0, 1):
        return None
    center = log(target / (1 - target))
    low = center - max(scores)
    high = center - min(scores)
    for _ in range(60):
        a = (low + high) / 2
        if fsum(sigmoid(s + a) for s in scores) < target * n:
            low = a
        else:
            high = a
    return (low + high) / 2


def decide(scores, prior):
    up = sum(prior[k] > 0 for k in scores)
    s, r = ([x[i] for x in scores.values()] for i in range(2))
    b = shift(s, up, 0.5)
    c = shift(s, up, 0)
    vr = shift(r, up, 0.5)
    result = {}
    for k, (v, w) in scores.items():
        d = direction(prior[k])
        flip = d * (v + b) < -EPS
        result[k] = (
            {
                "B": flip,
                "A": d < 0 and flip,
                "L": d > 0 and flip,
                "C": c is not None and d * (v + c) < -EPS,
                "R": d * (w + vr) < -EPS,
                "F": d * v < -EPS,
            },
            [v, v + b, w + vr, None if c is None else v + c],
        )
    return result


def replay(windows, clock, book, ids, train):
    data, (pair, history) = book
    receipt = history[data[0]]
    panel = (
        receipt["transfer"]["market16" if len(ids) == 16 else "market52"]
        if windows is data[2]["current"]
        else receipt["results"]["joint"]
    )
    fits = panel["all"]["audit"]["fits"]
    baseline = trend.replay(windows, clock, (data, pair), ids, train)
    out = []
    for w, z in zip(windows, baseline, strict=True):
        t = w["origin"]
        d = {k: c["forecast_pct"]["B"] for k, c in z["cities"].items()}
        pools = defaultdict(dict)
        for k, g in ids.items():
            group = g if g in train else "validation"
            profile = fits[t][group]
            beta = profile["B"][2]
            if beta is None:
                continue
            x = vector(pair, clock[t], k, d[k])
            if x is not None:
                pools[group][k] = (float(x @ beta), float(x @ profile["R"][2]))
        choices = {}
        for g, items in pools.items():
            for k, (flags, detail) in decide(items, d).items():
                choices[k] = (flags, [g, *detail])
        cells = {}
        for k, c in w["cities"].items():
            p = dict.fromkeys(ARMS, d[k])
            p["N"] = c["forecast_pct"]["N"]
            flags, record = choices.get(k, ({}, None))
            p.update({a: -d[k] / 2 for a, act in flags.items() if act})
            cells[k] = {**project(c, p), "anchor": record}
        out.append({"origin": t, "cities": cells})
    return out


def top(cs, key):
    values = [key(c) for c in cs]
    best = max(values)
    return mean(
        int(c["observed_sign"] == 1)
        for c, v in zip(cs, values, strict=True)
        if best - v <= EPS
    )


def shortlist(groups):
    days = []
    for (t, g), cs in groups.items():
        positives = sum(c["observed_sign"] == 1 for c in cs)
        negatives = sum(c["observed_sign"] == -1 for c in cs)
        days.append(
            [
                t,
                g,
                len(cs),
                positives,
                negatives,
                top(cs, lambda c: c["anchor"][1]),
                top(cs, lambda c: c["forecast_pct"]["D"]),
                positives / len(cs),
            ]
        )
    return {
        "days": days,
        "mixed": sum(a * b > 0 for _, _, _, a, b, *_ in days),
        "totals": [fsum(row[i] for row in days) for i in (5, 6, 7)],
    }


def audit(rows):
    by = defaultdict(list)
    events = []
    groups = defaultdict(list)
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        for label in trend.periods(t):
            by[label].extend(w["cities"].values())
        for k, c in w["cities"].items():
            by[band(c)].append(c)
            if c["anchor"]:
                g = c["anchor"][0]
                side = c["forecast_sign"]["D"]
                by["up" if side == 1 else "down"].append(c)
                if side < 0:
                    groups[t, g].append(c)
                if any(c["forecast_sign"][a] != side for a in "BCRF"):
                    events.append([t, k, *c["anchor"]])
    return {
        "events": events,
        "review": shortlist(groups),
        "slices": {
            tag: {a: paired(cs, a, "N") for a in ARMS[1:]} for tag, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    trend.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        for period in ("all", "recent"):
            section = g[period]
            checks[name + "_" + period + "_rise_gain"] = (
                section["by_truth"]["1"]["B-D"]["net"] > 0
            )
    return {}
