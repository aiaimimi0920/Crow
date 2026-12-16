"""Estimate relative sensitivity strictly from fully known historical quarters."""

from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_shibor import change
from .city_resale_votetwin import CLOCK


def cov(x, y):
    if len(x) != len(y) or len(x) < 2:
        raise ValueError("unpaired quarters")
    return len(x) * sum(a * b for a, b in zip(x, y, strict=True)) - sum(x) * sum(y)


def stability(x, y):
    max_drop = max(cov(x[:i] + x[i + 1 :], y[:i] + y[i + 1 :]) for i in range(len(x)))
    return [cov(x, y), max_drop]


def exposure(m, issue, cal, pool, days, prices):
    dates = [add_months(m, j) for j in range(-36, 0)]
    if not all(d in cal for d in dates):
        return None
    if max(str(cal[d][0]) for d in dates) >= issue:
        raise ValueError("unsettled history")
    cities = set(pool).intersection(*(cal[d][1].keys() for d in dates))
    changes = [change(days, prices, str(d), 0) for d in [*dates[::3], m]]
    if any(v is None for v in changes) or len(cities) < 9:
        return None
    costs = [v["twice"][1] for v in changes]
    speed = {
        k: [sum(cal[d][1][k] - 1000 for d in dates[j : j + 3]) for j in range(0, 36, 3)]
        for k in sorted(cities)
    }
    return costs, speed


def grade(fit, k):
    if not fit or k not in fit[1]:
        return {"actions": "", "missing": True}
    costs, speed = fit
    local = speed[k]
    peers = [v for c, v in speed.items() if c != k]
    centered = [
        x * 2 - int(2 * median(ref))
        for x, ref in zip(local, zip(*peers, strict=True), strict=True)
    ]
    rel = stability(costs[:-1], centered)
    raw = stability(costs[:-1], local)
    lag = stability(costs[1:], centered)
    flags = (
        ("P" if max(rel) < 0 else "")
        + ("B" if rel[0] < 0 else "")
        + ("C" if max(raw) < 0 else "")
        + ("D" if max(lag) < 0 else "")
    )
    return {
        "actions": flags,
        "peers": len(peers),
        "relative_cov": rel,
        "raw_cov": raw,
        "lag_cov": lag,
    }


def replay(g, cal, stage, prior, prices):
    tape = []
    days = list(prices)
    for w in g["windows"]:
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        rows = {}
        fits = {}
        for k, r in prior.get(w["origin"], {}).items():
            if "P" not in r["actions"]:
                continue
            group = "joint" if k in g["groups"]["joint"] else "market16"
            if group not in fits:
                fits[group] = exposure(
                    m, w["issued_on"], cal, g["groups"][group], days, prices
                )
            rows[k] = grade(fits[group], k)
        tape.append(
            {
                **{k: w[k] for k in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def outside(audit):
    events = [
        r
        for r in audit["ledger"]
        if "P" in r["actions"] and not "2016-09" <= r["origin"][:7] <= "2017-08"
    ]
    return {
        "n": len(events),
        "net": sum(r["net"] for r in events),
        "delta": sum(r["delta"] for r in events),
    }
