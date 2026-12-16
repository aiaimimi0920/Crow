"""Stress the prior missed-rise estimate against any one year of donor origins."""

from datetime import date
from math import fsum

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_resale_downpool import Pool, affinity, state
from .city_resale_flatfill import history
from .city_resale_upsplit import anchor
from .city_resale_yearmean import update
from .city_resale_zoneresidual import mature


def exposure(log, target, n):
    down, up = target
    observations = []
    for origin, p, q, total, wins in log:
        w = affinity(p, down, n) * affinity(q, up, n)
        observations.append(
            (date.fromisoformat(origin).replace(day=1), total * w, wins * w)
        )
    return observations


def fraction(sample):
    mass = fsum(x for _, x, _ in sample)
    return mass, (0.5 + fsum(y for _, _, y in sample)) / (mass + 1)


def pressure(sample, n):
    mass, rate = fraction(sample)
    if mass < n:
        raise ValueError("insufficient parent weight")
    first, last = sample[0][0], sample[-1][0]
    start = add_months(first, -11)
    low, light = (rate, None), (mass, None)
    annual, remaining = rate, mass
    while start <= last:
        stop = add_months(start, 12)
        keep = [row for row in sample if not start <= row[0] < stop]
        weight, value = fraction(keep)
        if weight < light[0]:
            light = weight, str(start)[:7]
        if value < low[0]:
            low = value, str(start)[:7]
        if start.month == 1:
            remaining = min(remaining, weight)
            annual = min(annual, value)
        start = add_months(start, 1)
    rates = {"A": rate, "D": low[0]}
    if remaining >= n:
        rates["B"] = annual
    if light[0] >= n:
        rates.update(P=low[0], C=rate)
    return {
        "rates": rates,
        "min_weight": light,
        "lowest": low,
        "annual_weight": remaining,
    }


def predict(model, point, previous):
    trace, pred = model.predict(point)
    if trace != previous:
        raise ValueError("different parent clock or probabilities")
    if "P" not in trace.get("rates", {}):
        return None, {}
    features, order = point
    n = len(model.donors)
    q = pressure(exposure(model.log, features, n), n)
    if q["rates"]["A"] != trace["rates"]["P"]:
        raise ValueError("different weighted rate")
    columns = {}
    values = list(order.values())
    for arm, rate in q["rates"].items():
        columns[arm] = anchor(values, rate) if any(values) else [rate] * len(values)
    scores = {}
    for i, k in enumerate(order):
        p = {a: v[i] for a, v in columns.items()}
        if p["A"] != pred[k]["P"] or any(v > p["A"] + 1e-12 for v in p.values()):
            raise ValueError("invalid stressed score")
        scores[k] = p
    return q, scores


def replay(g, cal, lag):
    groups = {k: set(v) for k, v in g["groups"].items()}
    if (groups["joint"] | groups["market16"] | groups["donors"]) & set(HOLDOUT_CITIES):
        raise ValueError("reserved city")
    pairs = {"joint": "market16", "market16": "donors"}
    pools = {k: Pool(groups[d], groups[k]) for k, d in pairs.items()}
    seq = g["windows"]
    saved = []
    tape = []
    cursor = 19
    for i, w in enumerate(seq):
        m = history(cal, w, lag)[-1]
        saved.append(
            {
                k: state(w, cal, m, groups[k]) if i >= 19 else None
                for k in ("joint", "market16", "donors")
            }
        )
        while cursor < i and mature(
            seq[cursor], cal, m, date.fromisoformat(w["issued_on"])
        ):
            for k, d in pairs.items():
                pools[k].learn(seq[cursor], saved[cursor][d])
            cursor += 1
        stress = {}
        scores = {}
        for k, model in pools.items():
            stress[k], vals = predict(model, saved[i][k], w["pool_fit"][k])
            scores.update(vals)
        cells = {}
        for k, c in w["cities"].items():
            p = scores.get(k, {})
            if p.get("A") != c["pool_p"].get("P"):
                raise ValueError("prior action probability changed")
            flags = "".join(a for a in "PABCD" if p.get(a, 0) > 0.5)
            if flags and "A" not in flags:
                raise ValueError("new signal from a lower probability")
            cells[k] = {**update(c, flags), "block_p": p}
        tape.append({**w, "cities": cells, "block": stress})
    return tape
