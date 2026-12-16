"""Did previously rising peers already give back their gains? As-of decisions."""

from datetime import date
from math import prod

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_direction import direction
from .city_resale_flatfill import history

ARMS = "PUDRAB"


def quarter(ticks):
    if len(ticks) != 3:
        raise ValueError("need a complete quarter")
    if prod(2 * v - 1 for v in ticks) > 2000**3:
        return 1
    return -int(prod(2 * v + 1 for v in ticks) < 2000**3)


def slowing(ticks):
    return (2 * ticks[-1] + 1) ** 3 < prod(2 * v - 1 for v in ticks[-4:-1])


def classify(old, now, members):
    prior = [now[k] for k in members if old[k] == 1]
    if not members:
        raise ValueError("empty voter pool")
    net = sum(prior)
    broad = 2 * len(prior) >= len(members)
    state = (
        "narrow"
        if not broad
        else "continued"
        if net > 0
        else "tied"
        if not net
        else "gave_back"
    )
    return {
        "size": len(members),
        "prior": len(prior),
        "up": prior.count(1),
        "down": prior.count(-1),
        "state": state,
        "all_down": broad and sum(now[k] for k in members) < 0,
    }


def predict(leader, eligible, slow, donors, refs):
    d, r = (p["state"] == "gave_back" for p in (donors, refs))
    flags = {
        "P": d and slow,
        "U": slow,
        "D": d,
        "R": r and slow,
        "A": d and r and slow,
        "B": donors["all_down"] and slow,
    }
    return {a: -leader / 2 if eligible and flags[a] else leader for a in ARMS}


def evidence(cal, keys, lag, pools, targets):
    m = history(cal, keys, lag)[-1]
    months = [add_months(m, j) for j in range(-5, 1)]
    if months[0] < min(cal):
        return {}, {}
    if any(str(cal[d][0]) > keys["issued_on"] for d in months):
        raise ValueError("future observation")
    names = set(targets).union(*pools.values())
    if names.intersection(HOLDOUT_CITIES):
        raise ValueError("reserved city")
    paths = {}
    for k in names:
        if any(k not in cal[d][1] for d in months):
            if (
                k in pools["donors"]
                or k in pools["market16"]
                or months[0] >= date(2013, 1, 1)
            ):
                raise ValueError("missing monthly observation")
            continue
        paths[k] = [cal[d][1][k] for d in months]
    old = {k: quarter(row[:3]) for k, row in paths.items()}
    now = {k: quarter(row[3:]) for k, row in paths.items()}
    signals = {}
    for tag, pool in pools.items():
        signals[tag] = {"all": classify(old, now, pool)}
        for k in pool.intersection(targets):
            signals[tag][k] = classify(old, now, pool - {k})
    return paths, signals


def decide(cal, keys, lag, pools, calls):
    paths, signals = evidence(cal, keys, lag, pools, calls)
    cells = {}
    for k, f in calls.items():
        leader = f["L"]
        available = k in paths
        eligible = (
            available
            and direction(leader) == 1
            and paths[k][-1] > 1000
            and quarter(paths[k][-3:]) == 1
        )
        slow = available and slowing(paths[k])
        if available:
            d, r = [
                signals[tag].get(k, signals[tag]["all"])
                for tag in ("donors", "market16")
            ]
            overlay = predict(leader, eligible, slow, d, r)
        else:
            overlay = dict.fromkeys(ARMS, leader)
        pct = {**f, **overlay}
        signs = {a: direction(v) for a, v in pct.items()}
        if len(set(map(bool, signs.values()))) != 1:
            raise ValueError("changed coverage")
        cells[k] = {
            "forecast_pct": pct,
            "forecast_sign": signs,
            "eligible": eligible,
            "slow": slow,
            "available": available,
        }
    return {**keys, "votes": signals, "cities": cells}


def replay(rows, cal, lag, pools):
    tape = []
    for w in rows:
        keys = {k: w[k] for k in ("origin", "issued_on", "reference_month")}
        calls = {
            k: {a: c["forecast_pct"][a] for a in "NL"} for k, c in w["cities"].items()
        }
        pred = decide(cal, keys, lag, pools, calls)
        for k, c in pred["cities"].items():
            saved = w["cities"][k]
            c.update(
                observed_pct=saved["observed_pct"], observed_sign=saved["observed_sign"]
            )
        tape.append(pred)
    return tape
