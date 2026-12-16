"""Reassess calls already following a broad move; never undo an earlier trial for credit."""

from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_loadbridge import adverse
from .city_resale_tailturn import POOLS, change, fronts, summarize
from .city_resale_yearmean import update


def panel(cal, end, size, keys):
    months = [add_months(end, j) for j in range(1 - size, 1)]
    if not all(m in cal and keys <= cal[m][1].keys() for m in months):
        return None
    if any(cal[m][0] > cal[end][0] for m in months):
        raise ValueError("late price in historical event")
    return {k: [cal[m][1][k] for m in months] for k in keys}


def year_votes(annual, h, pools, city):
    if not annual:
        return None
    return [
        [
            sum(
                h * (prod(2 * v - h for v in annual[j]) - 2000**12) > 0
                for j in pool - {city}
            ),
            len(pool - {city}),
        ]
        for pool in pools
    ]


def events(cal, end, pools):
    keys = set.union(*pools)
    data = panel(cal, end, 6, keys)
    if not data:
        return {}
    found = {}
    for h in (1, -1):
        features = {k: change(v, h) for k, v in data.items()}
        full = [fronts(features, p, None)["strict"] for p in pools]
        if not any(full):
            continue
        annual = panel(cal, add_months(end, -3), 12, keys)
        for i, pool in enumerate(pools):
            if not full[1 - i]:
                continue
            for k in pool:
                if not fronts(features, pool, k)["strict"]:
                    continue
                if k in found:
                    raise ValueError("two majority directions")
                votes = year_votes(annual, h, pools, k)
                found[k] = {
                    "h": h,
                    "month": str(end)[:7],
                    "votes": votes,
                    "long": bool(votes and all(2 * a > n for a, n in votes)),
                }
    return found


def decision(recent, sign, last, excluded):
    if not sign or excluded:
        return None
    for age, info in enumerate(recent):
        if info is None:
            continue
        if info["h"] != -sign:
            return None
        stalled = sign * (last - 1000) <= 0
        long = info["long"]
        flags = ("P" if long and stalled else "") + ("B" if long else "")
        return dict(
            info, age=age, stalled=stalled, actions=flags + ("CD" if stalled else "D")
        )
    return None


def replay(g, cal, lag):
    pools = [set(g["groups"][k]) for k in POOLS]
    cache, tape = {}, []
    for i, w in enumerate(g["windows"]):
        end = history(cal, w, lag)[-1]
        dates = [add_months(end, -j) for j in range(3)] if i >= 19 else []
        for d in dates:
            if cal[d][0] > cal[end][0]:
                raise ValueError("future event")
            if d not in cache:
                cache[d] = events(cal, d, pools)
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            old = f["A"] != f["J"]
            info = decision(
                [cache[d].get(k) for d in dates],
                c["forecast_sign"]["J"],
                cal[end][1][k],
                old or f["A"] != f["P"],
            )
            flags = "PABCD" if old else info["actions"] if info else ""
            r = update(c, flags)
            if r["forecast_pct"]["A"] != f["A"]:
                raise ValueError("changed A")
            cells[k] = dict(r, tailfade=info)
        tape.append({**w, "cities": cells})
    return tape


def audit(seq, members, cal):
    rows = []
    for w in seq:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        for k in members:
            c = w["cities"][k]
            z = c["tailfade"]
            if not z:
                continue
            h = c["forecast_sign"]["J"]
            f, y = c["forecast_pct"]["A"], c["observed_pct"]
            ticks = [cal[add_months(t, j)][1][k] for j in range(1, 7)]
            m = date.fromisoformat(z["month"] + "-01")
            past = [cal[add_months(m, j)][1][k] for j in (-2, -1, 0)]
            rows.append(
                {
                    "city": k,
                    "origin": w["origin"],
                    "issued": w["issued_on"],
                    "event": z["month"],
                    "age": z["age"],
                    "h": h,
                    "actions": z["actions"],
                    "event_quarter_pct": (prod(past) - 10**9) / 10**7,
                    "actual": y,
                    "net": -h * c["observed_sign"],
                    "adverse": adverse(ticks, h),
                    "delta": abs(-f / 2 - y) - abs(f - y),
                }
            )
    out = {"ledger": rows}
    for a in "PBCD":
        selected = [r for r in rows if a in r["actions"]]
        out[a] = {
            **summarize(rows, a),
            "without_2023": sum(
                r["net"] for r in selected if r["origin"][:4] != "2023"
            ),
            "by_age": [
                [
                    sum(r["age"] == j for r in selected),
                    sum(r["net"] for r in selected if r["age"] == j),
                ]
                for j in range(3)
            ],
        }
    return out
