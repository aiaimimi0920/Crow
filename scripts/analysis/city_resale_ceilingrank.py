"""Require absolute local evidence in the cities supplying a dominance veto."""

from collections import defaultdict

from . import city_resale_rolloff as trend
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_blindwave import selection
from .city_resale_ceiling import band
from .city_resale_dominance import features, match
from .city_reversal_metrics import paired

ARMS = "NBDMEAR"
PAIRS = (
    tuple(a + "-N" for a in ARMS[1:])
    + tuple("B-" + a for a in ARMS[2:])
    + tuple(a + "-D" for a in ARMS[3:])
)
NEUTRAL = (2000, 2000**3, 2000**6)


def exceeds(side, x, y):
    return x[0] > y[2] if side == 1 else x[2] < y[0]


def witnesses(k, side, inputs, pool):
    count = both = 0
    target = inputs[k]
    for j in pool:
        source = inputs[j]
        if all(exceeds(side, source[i], target[i]) for i in range(3)):
            count += 1
            if all(exceeds(side, source[i], target[i]) for i in range(3, 6)):
                both += 1
    return count, both


def sources(inputs, prior, ids, train):
    groups = defaultdict(list)
    for k, data in inputs.items():
        side = -direction(prior[k])
        if (
            side
            and ids[k] in train
            and all(exceeds(side, data[i], (v, v, v)) for i, v in enumerate(NEUTRAL))
        ):
            groups[side].append(k)
    return groups


def veto(side, count, both):
    return {
        "B": side == 1 and both >= 2,
        "M": side == -1 and both >= 2,
        "E": both >= 2,
        "A": side == 1 and both >= 1,
        "R": side == 1 and count >= 2,
    }


def replay(windows, clock, book, ids, train):
    baseline = trend.replay(windows, clock, book, ids, train)
    out = []
    for w, z in zip(windows, baseline, strict=True):
        t = w["origin"]
        inputs = features(book[1], clock[t], ids)
        prior = {k: c["forecast_pct"]["B"] for k, c in z["cities"].items()}
        swapped = match(prior, inputs, "B")["B"]
        groups = sources(inputs, prior, ids, train)
        cells = {}
        for k, c in w["cities"].items():
            d = prior[k]
            side = direction(d)
            p = dict.fromkeys(ARMS, d)
            p["N"] = c["forecast_pct"]["N"]
            record = None
            if side and inputs:
                pool = [j for j in groups[side] if ids[j] != ids[k]]
                count, both = witnesses(k, side, inputs, pool)
                p.update(
                    {a: -d / 2 for a, act in veto(side, count, both).items() if act}
                )
                if count or k in swapped:
                    record = [side, count, both, k in swapped]
            cells[k] = {**project(c, p), "veto": record}
        out.append({"origin": t, "cities": cells, "swapped": bool(swapped)})
    for i, w in enumerate(out):
        blocked = any(x["swapped"] for x in out[max(0, i - 5) : i + 6])
        for c in w["cities"].values():
            c["overlap"] = blocked
    return out


def audit(rows):
    by = defaultdict(list)
    batches = defaultdict(list)
    events = []
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        for label in trend.periods(t):
            by[label].extend(w["cities"].values())
        for k, c in w["cities"].items():
            by[band(c)].append(c)
            side = c["forecast_sign"]["D"]
            if side:
                batches[t, side].append(c)
            detail = c["veto"]
            if detail:
                events.append([t, k, *detail, c["overlap"]])
            if not detail or not detail[-1]:
                by["unpaired"].append(c)
            if not c["overlap"]:
                by["distinct"].append(c)
    return {
        "events": events,
        "selection": {a: selection(batches, a) for a in ARMS if a not in "ND"},
        "slices": {
            tag: {a: paired(cs, a, "N") for a in ARMS[1:]} for tag, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    trend.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        for period in ("all", "recent"):
            section = g[period]
            for a, z in section["audit"]["selection"].items():
                if z["actual"] != section["pairs"][a + "-D"]["net"]:
                    raise ValueError("unreconciled directional totals")
            checks[name + "_" + period + "_up_preserved"] = (
                section["by_truth"]["1"]["B-D"]["net"] >= 0
            )
    return {}
