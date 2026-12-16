"""Condition the fixed downturn alerts on pre-stall city-market co-movement."""

from collections import Counter
from math import fsum

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_yearmean import update


def covariance(x, y):
    pairs = list(zip(x, y, strict=True))
    n = len(pairs)
    a, b = sum(x), sum(y)
    c = sum(u * v for u, v in pairs)
    return n * c - a * b, min(
        (n - 1) * (c - u * v) - (a - u) * (b - v) for u, v in pairs
    )


def sign(x):
    return (x > 0) - (x < 0)


def evidence(paths, regions, city):
    if paths is None:
        return None
    x = paths[city]
    peers = [v for k, v in paths.items() if regions[k] != regions[city]]
    if not peers or len(x) != 12:
        raise ValueError("invalid co-movement window")
    market = [sum(t) for t in zip(*peers, strict=True)]
    full, worst = covariance(x, market)
    binary, low = covariance(list(map(sign, x)), list(map(sign, market)))
    return {
        "full": full,
        "worst": worst,
        "binary": binary,
        "low": low,
        "peers": len(peers),
        "positive": sum(covariance(x, v)[0] > 0 for v in peers),
    }


def flags(z):
    if z is None:
        return "PABCD"
    positive = z["full"] > 0
    tests = (
        positive and z["worst"] > 0,
        True,
        positive,
        min(z["binary"], z["low"]) > 0,
        2 * z["positive"] > z["peers"],
    )
    return "".join(a for a, t in zip("PABCD", tests, strict=True) if t)


def panel(cal, m, issued, regions):
    months = [add_months(m, j) for j in range(-14, -2)]
    if any(d not in cal or not regions.keys() <= cal[d][1].keys() for d in months):
        return None
    if any(str(cal[d][0]) > issued for d in months):
        raise ValueError("late market input")
    return {k: [cal[d][1][k] - 1000 for d in months] for k in regions}


def replay(g, cal, lag, regions):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        paths = panel(cal, m, w["issued_on"], regions)
        cells = {}
        for k, c in w["cities"].items():
            old = c["load_rank"]
            active = "J" in old
            raw = "R" in old
            if active != ("A" in c["flags"]):
                raise ValueError("different original action")
            z = evidence(paths, regions, k) if active or raw else None
            cells[k] = {
                **update(c, flags(z) if active else ""),
                "co_move": z,
                "raw_action": raw,
            }
        tape.append({**w, "cities": cells})
    return tape


def audit(seq, members):
    counts: Counter = Counter()
    expected = []
    ledger = []
    due = {}
    for i, w in enumerate(seq):
        pool = []
        retained = 0
        for k in members:
            c = w["cities"][k]
            gain = -c["observed_sign"]
            z = c["co_move"]
            if c["raw_action"]:
                counts.update(raw=gain, raw_n=1)
                if "P" in flags(z):
                    counts.update(raw_kept=gain, raw_kept_n=1)
            if "A" not in c["flags"]:
                continue
            keep = "P" in c["flags"]
            if z is not None:
                pool.append(gain)
                retained += int(keep)
            name = "short" if z is None else "kept" if keep else "removed"
            counts[name] += gain
            counts[name + "_n"] += 1
            if not keep:
                continue
            ledger.append([w["origin"], w["reference_month"], k, gain])
            if not w["origin"].startswith("2014-"):
                counts.update(outside=gain, outside_n=1)
            if i >= due.get(k, 0):
                due[k] = i + 6
                counts.update(spaced=gain, spaced_n=1)
        if pool:
            expected.append(retained * sum(pool) / len(pool))
    return {"counts": counts, "ledger": ledger, "expected": fsum(expected)}


def deduplicate(a, b):
    seen = {}
    for origin, m, k, gain in sorted(a + b):
        seen.setdefault((m, k), gain)
    return {
        "unique": len(seen),
        "net": sum(seen.values()),
        "common": len(a) + len(b) - len(seen),
    }
