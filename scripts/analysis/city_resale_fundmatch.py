"""Match funding directions as observed at each origin, not at training time."""

from collections import Counter
from datetime import date
from math import fsum

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_resale_downblock import exposure, fraction
from .city_resale_downpool import Pool, state
from .city_resale_flatfill import history
from .city_resale_upsplit import anchor
from .city_resale_yearmean import update
from .city_resale_zoneresidual import mature
from .run_city_buyer_funds import latest


def funding(rows, w):
    r = latest(rows, w["origin"], w["issued_on"])
    if not r:
        return {"month": None, "pair": None}
    m = r["observation_month"]
    if not m < w["origin"][:7] or r["public_by_day"][:7] <= m:
        raise ValueError("invalid funding month")
    x, y = r["mortgage_yoy_tenths"], r["deposit_yoy_tenths"]
    pair = "".join("+" if v > 0 else "-" for v in (x, y)) if x and y else None
    return {"month": m, "by": r["public_by_day"], "pair": pair}


def match(sample, signals, now, n):
    pools = {"A": sample, "D": [], "B": [], "C": [], "P": []}
    for row in sample:
        old = signals[row[0]]
        if not now or not old:
            continue
        pools["D"].append(row)
        if now[0] == old[0]:
            pools["B"].append(row)
        if now[1] == old[1]:
            pools["C"].append(row)
        if now == old:
            pools["P"].append(row)
    rates, weights, share = {}, {}, {}
    for a, subset in pools.items():
        mass, rate = fraction(subset)
        weights[a] = mass
        if mass >= n:
            rates[a] = rate
            share[a] = fsum(y for m, _, y in subset if m.year == 2015) / (1 + mass)
    if "A" not in rates:
        raise ValueError("missing base support")
    return {"rates": rates, "mass": weights, "from_2015": share}, pools["P"]


def leave_year(sample):
    # Nonnegative weights: a heaviest 12-month span starts at a sample date.
    return min(
        fsum(mass for m, mass, _ in sample if not start <= m < stop)
        for start, _, _ in sample
        for stop in [add_months(start, 12)]
    )


def predict(model, point, previous, signals, now):
    trace, _ = model.predict(point)
    if trace != previous:
        raise ValueError("different price history")
    if "P" not in trace.get("rates", {}):
        return None, {}, {}
    features, order = point
    n = len(model.donors)
    info, kept = match(exposure(model.log, features, n), signals, now, n)
    if info["rates"]["A"] != trace["rates"]["P"]:
        raise ValueError("different baseline")
    if "P" in info["rates"]:
        info["supported_after_drop"] = leave_year(kept) >= n
    pred = {k: {} for k in order}
    values = list(order.values())
    for a, rate in info["rates"].items():
        probs = anchor(values, rate) if any(values) else [rate] * len(values)
        for k, p in zip(order, probs, strict=True):
            pred[k][a] = p
    return info, pred, order


def replay(g, cal, lag, rows):
    groups = {k: set(v) for k, v in g["groups"].items()}
    if set().union(*groups.values()) & set(HOLDOUT_CITIES):
        raise ValueError("reserved city")
    pairs = {"joint": "market16", "market16": "donors"}
    pools = {k: Pool(groups[d], groups[k]) for k, d in pairs.items()}
    seq = g["windows"]
    saved, tape, signals = [], [], {}
    cursor = 19
    for i, w in enumerate(seq):
        m = history(cal, w, lag)[-1]
        issued = date.fromisoformat(w["issued_on"])
        if issued.isoformat() >= rows[0]["input_available_at"][:10]:
            raise ValueError("review actual retrieval")
        info = funding(rows, w)
        signals[date.fromisoformat(w["origin"]).replace(day=1)] = info["pair"]
        saved.append(
            {
                k: state(w, cal, m, groups[k]) if i >= 19 else None
                for k in ("joint", "market16", "donors")
            }
        )
        while cursor < i and mature(seq[cursor], cal, m, issued):
            for k, d in pairs.items():
                pools[k].learn(seq[cursor], saved[cursor][d])
            cursor += 1
        fits, scores, ranks = {}, {}, {}
        for k, model in pools.items():
            fits[k], vals, order = predict(
                model, saved[i][k], w["pool_fit"][k], signals, info["pair"]
            )
            scores.update(vals)
            ranks.update(order)
        cells = {}
        for k, c in w["cities"].items():
            p = scores.get(k, {})
            if p.get("A") != c["block_p"].get("A"):
                raise ValueError("different base score")
            flags = "".join(a for a in "PABCD" if p.get(a, 0) > 0.5)
            cells[k] = {**update(c, flags), "fund_p": p, "fund_rank": ranks.get(k)}
        tape.append({**w, "cities": cells, "fund_pair": info, "matched": fits})
    return tape


def hindsight(rows):
    """Unattainable timing benchmarks. Never called from replay or used for gates."""
    total = len(rows)
    hits = sum(y > 0 for _, y in rows)
    rate = hits / total
    scores = [x for x, _ in rows]
    probs = anchor(scores, rate) if 0 < hits < total else [rate] * total
    by_rank: Counter = Counter()
    picked = []
    for (x, y), p in zip(rows, probs, strict=True):
        by_rank[x] += y
        if p > 0.5:
            picked.append(y)
    best = running = 0
    for x in sorted(by_rank, reverse=True):
        running += by_rank[x]
        best = max(best, running)
    return {
        "months": 1,
        "rises": hits,
        "batch": max(0, running),
        "prefix": best,
        "exact_net": sum(picked),
        "exact_actions": len(picked),
        "exact_saved": picked.count(1),
    }
