"""Synchronous relative turns and an exact same-sign peer counterfactual."""

from collections import Counter
from math import comb
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import bounds, history
from .city_resale_yearmean import update


def turn(local, peers, h, strict):
    low, high = (0, 2) if strict else (1, 1)
    a, b = local
    if h < 0:
        low, high = high, low
    slow = h * (a[low] - b[high]) > 0
    if not slow or len(peers) < 8:
        return slow, False
    before = median(x[0][high] for x in peers)
    after = median(x[1][low] for x in peers)
    return slow, h * (a[low] - before) > 0 and h * (b[high] - after) < 0


def flags(own, others):
    _, alert, point = own
    confirmed = sum(o[1] for o in others)
    yes = (
        alert and confirmed > 0,
        alert,
        alert and bool(others) and confirmed == len(others),
        alert and any(o[0] for o in others),
        point and any(o[2] for o in others),
    )
    return "".join(k for k, v in zip("PABCD", yes, strict=True) if v)


def snapshot(cal, w, lag, mapping):
    months = history(cal, w, lag)
    prior = [add_months(m, -3) for m in months]
    if w["cities"].keys() != mapping.keys() or any(
        m not in cal or not mapping.keys() <= cal[m][1].keys() for m in prior + months
    ):
        return {}
    if max(cal[m][0] for m in prior) > cal[months[-1]][0]:
        raise ValueError("late previous quarter")
    quarters = {
        k: [bounds([cal[m][1][k] for m in seq]) for seq in (prior, months)]
        for k in mapping
    }
    out = {}
    for h in (-1, 1):
        pool = [k for k, c in w["cities"].items() if c["forecast_sign"]["J"] == h]
        signals = {}
        for k in pool:
            peers = [quarters[u] for u in pool if u != k]
            slow, alert = turn(quarters[k], peers, h, True)
            point = turn(quarters[k], peers, h, False)[1]
            signals[k] = (slow, alert, point)
        for k, local in signals.items():
            same = [
                v for u, v in signals.items() if k != u and mapping[k] == mapping[u]
            ]
            out[k] = flags(local, same)
    return out


def replay(g, cal, lag, mapping):
    seq = []
    for w in g["windows"]:
        fired = snapshot(cal, w, lag, mapping)
        cells = {k: update(c, fired.get(k, "")) for k, c in w["cities"].items()}
        seq.append({**w, "cities": cells, "complete": bool(fired)})
    return seq


def chance(total, good, draws):
    if not (0 <= good <= total and 0 <= draws <= total):
        raise ValueError("invalid matching pool")
    return 1 - comb(total - good, draws) / comb(total, draws)


def comparisons(seq, mapping):
    for w in seq:
        if not w["complete"]:
            continue
        for h in (-1, 1):
            pool = {
                k: c for k, c in w["cities"].items() if c["forecast_sign"]["J"] == h
            }
            alerts = {k for k, c in pool.items() if "A" in c["flags"]}
            errors = {k for k, c in pool.items() if c["observed_sign"] == -h}
            for k in sorted(alerts | errors):
                same = {u for u in pool if u != k and mapping[u] == mapping[k]}
                if not same:
                    continue
                n, size = len(pool) - 1, len(same)
                yield {
                    "origin": w["origin"],
                    "city": k,
                    "province": mapping[k],
                    "local": k in alerts,
                    "peer": bool(same & alerts),
                    "random_peer": chance(n, len(alerts - {k}), size),
                    "error": k in errors,
                    "peer_error": bool(same & errors),
                    "random_error": chance(n, len(errors - {k}), size),
                    "gain": -h * pool[k]["observed_sign"],
                }


def audit(rows, members):
    pool = [r for r in rows if r["city"] in members]
    alerts = [r for r in pool if r["local"]]
    errors = [r for r in pool if r["error"]]
    actions = [r for r in alerts if r["peer"]]
    expected = sum(r["random_peer"] for r in alerts)
    random_net = sum(r["gain"] * r["random_peer"] for r in alerts)
    by_region: Counter = Counter()
    for r in actions:
        by_region[r["province"]] += r["gain"]
    net = by_region.total()
    return {
        "actions": len(actions),
        "net": net,
        "random_n": expected,
        "random_net": random_net,
        "rescaled_net": random_net * len(actions) / expected if expected else None,
        "errors_with_peers": len(errors),
        "synchronous_errors": sum(r["peer_error"] for r in errors),
        "expected_sync": sum(r["random_error"] for r in errors),
        "net_by_province": dict(by_region),
        "drop_province": net - max([0, *by_region.values()]),
        "no_hubei": net - by_region["湖北"],
        "events": [[r["origin"], r["city"], r["gain"]] for r in actions],
    }
