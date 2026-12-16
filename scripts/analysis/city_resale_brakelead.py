"""Identify a sharp relative recovery before the three-month return turns positive."""

from collections import Counter, defaultdict
from datetime import date
from math import prod
from statistics import median

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_resale_flatfill import history
from .city_resale_rareshare import POOLS
from .city_resale_yearmean import update


def pulses(x):
    return [2 * c - a - b for a, b, c in zip(x, x[1:], x[2:], strict=False)]


def features(paths):
    if not paths or any(len(p) != 27 for p in paths.values()):
        raise ValueError("incomplete market path")
    # Work in half ticks even for an even-sized market.
    centers = [int(2 * median(col)) for col in zip(*paths.values(), strict=True)]
    changes = pulses(centers)
    current = {k: 2 * pulses(p)[-1] for k, p in paths.items()}
    high = max(current.values())
    unique = list(current.values()).count(high) == 1
    out = {}
    for k, p in paths.items():
        raw = [2 * x for x in pulses(p)]
        hist = [x - y for x, y in zip(raw, changes, strict=True)]
        b = hist[-1]
        entry = [
            prod(p[-3:]) <= 1000**3,
            max(p[-3:-1]) < 1000,
            2 * p[-1] > centers[-1],
            b > 0,
        ]
        level = entry.index(False) if False in entry else len(entry)
        own = b > max(hist[:-1])
        first = unique and current[k] == high
        uncentered = raw[-1] > max(0, *raw[:-1])
        tests = (own and first, own, first, first and uncentered, True)
        flags = "".join(
            a for a, on in zip("PABCD", tests, strict=True) if on and level == 4
        )
        out[k] = {"level": level, "b": b, "actions": flags}
    return out


def replay(g, cal, lag):
    pools = {k: set(g["groups"][k]) for k in POOLS}
    cities = set().union(*pools.values())
    if cities & set(HOLDOUT_CITIES) or pools["joint"] & pools["market16"]:
        raise ValueError("invalid market")
    result = []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        dates = [add_months(m, j) for j in range(-26, 1)]
        if any(str(cal[d][0]) > w["issued_on"] for d in dates if d in cal):
            raise ValueError("price released after issue")
        signals = {}
        if i >= 19:
            if cities != w["cities"].keys():
                raise ValueError("changed market")
            for group, keys in pools.items():
                down = [k for k in keys if w["cities"][k]["forecast_sign"]["J"] < 0]
                ok = 2 * len(down) > len(keys) and all(
                    d in cal and keys <= cal[d][1].keys() for d in dates
                )
                if ok != bool(w["rare"][group]):
                    raise ValueError("different majority or availability")
                if ok:
                    paths = {k: [cal[d][1][k] for d in dates] for k in sorted(keys)}
                    z = features(paths)
                    signals.update({k: z[k] for k in down})
        cells = {}
        for k, c in w["cities"].items():
            signal = signals.get(k)
            flags = signal["actions"] if signal else ""
            cells[k] = {**update(c, flags), "brake": signal}
        result.append({**w, "cities": cells})
    return result


def ceiling(events):
    gains: Counter = Counter()
    for b, y in events:
        gains[b] += y
    best = total = 0
    for k in sorted(gains, reverse=True):
        total += gains[k]
        best = max(best, total)
    return best


def audit(seq, members, cal):
    counts: dict[str, Counter] = defaultdict(Counter)
    ledger = []
    rows = []
    monthly = 0
    for w in seq:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        batch = []
        for k in members:
            c = w["cities"][k]
            if c["forecast_sign"]["J"] >= 0:
                continue
            y = c["observed_sign"]
            ticks = [cal[add_months(t, j)][1][k] for j in range(1, 7)]
            if abs((prod(ticks) - 1000**6) / 10**16 - c["observed_pct"]) > 1e-7:
                raise ValueError("different target price")
            robust = prod(2 * v - 1 for v in ticks) > 2000**6
            stages = ["down"]
            r = c["brake"]
            if r:
                stages.extend(
                    ("majority", "quarter", "falling", "above", "D")[: r["level"] + 1]
                )
                stages.extend(a for a in c["flags"] if a != "D")
                if "D" in c["flags"]:
                    batch.append((r["b"], y))
                if "P" in c["flags"]:
                    ledger.append([w["origin"], k, r["b"], y, robust])
            for name in stages:
                counts[name].update(
                    n=1, up=int(y > 0), wrong=int(y < 0), net=y, robust=int(robust)
                )
        monthly += ceiling(batch)
        rows.extend(batch)
    return {
        "counts": counts,
        "monthly": monthly,
        "single": ceiling(rows),
        "ledger": ledger,
    }
