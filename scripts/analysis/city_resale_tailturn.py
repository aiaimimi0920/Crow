"""Use the same old-quarter leaders and laggards for both quarters."""

from collections import Counter
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_loadbridge import adverse
from .city_resale_loadlease import describe
from .city_resale_yearmean import update

POOLS = ("joint", "market16")


def change(ticks, h):
    old = prod(ticks[:3]) - 1000**3
    before = prod(2 * v - h for v in ticks[:3])
    after = prod(2 * v + h for v in ticks[3:])
    return h * old, h * (after - before) < 0, h * (after - 2000**3) < 0


def fronts(data, pool, city):
    rows = sorted(data[k] for k in pool if k != city)
    n = len(rows)
    q = (n + 3) // 4
    a, b = rows[q - 1][0], rows[-q][0]
    same = sum(v > 0 for v, _, _ in rows)
    out = {
        "size": n,
        "same": same,
        "low": a,
        "high": b,
        "strict": False,
        "loose": False,
    }
    if a == b or 2 * same <= n:
        return out
    weak = [v for v in rows if v[0] <= a]
    strong = [v for v in rows if v[0] >= b]
    ws = sum(v[1] for v in weak)
    wo = sum(v[2] for v in weak)
    ss = sum(v[1] for v in strong)
    loose = 2 * ss > len(strong) and 2 * wo > len(weak)
    return dict(
        out,
        weak=[len(weak), ws, wo],
        strong=[len(strong), ss],
        loose=loose,
        strict=loose and 2 * ws > len(weak),
    )


def actions(own, other):
    a, b = own["strict"], other["strict"]
    return "".join(
        k
        for k, flag in (
            ("P", a and b),
            ("B", a),
            ("C", b),
            ("D", own["loose"] and other["loose"]),
        )
        if flag
    )


def plan(calls, tick_map, pools):
    features = {h: {k: change(v, h) for k, v in tick_map.items()} for h in (-1, 1)}
    plans = {}
    for k, h in calls.items():
        if not h or h * (tick_map[k][-1] - 1000) > 0:
            continue
        i = int(k in pools[1])
        own, other = (fronts(features[h], pools[j], k) for j in (i, 1 - i))
        plans[k] = {"own": own, "other": other, "actions": actions(own, other)}
    return plans


def replay(g, cal, lag):
    pools = [set(g["groups"][key]) for key in POOLS]
    keys = set.union(*pools)
    if len(keys) != 68 or tuple(map(len, pools)) != (52, 16):
        raise ValueError("unexpected pools")
    tape = []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        months = [add_months(m, j) for j in range(-5, 1)]
        if i >= 19 and keys != w["cities"].keys():
            raise ValueError("unbalanced price panel")
        ready = i >= 19 and all(q in cal and keys <= cal[q][1].keys() for q in months)
        plans = {}
        if ready:
            if max(str(cal[q][0]) for q in months) > w["issued_on"]:
                raise ValueError("unpublished price")
            ticks = {k: [cal[q][1][k] for q in months] for k in keys}
            calls = {
                k: c["forecast_sign"]["J"]
                for k, c in w["cities"].items()
                if c["forecast_pct"]["A"] == c["forecast_pct"]["J"]
            }
            plans = plan(calls, ticks, pools)
        cells = {}
        for k, c in w["cities"].items():
            prev = c["forecast_pct"]
            flags = "PABCD" if prev["A"] != prev["J"] else ""
            if k in plans:
                flags = plans[k]["actions"]
            r = update(c, flags)
            if r["forecast_pct"]["A"] != prev["A"]:
                raise ValueError("different A")
            cells[k] = dict(r, tailturn=plans.get(k))
        tape.append({**w, "cities": cells, "tail_ready": ready})
    return tape


def summarize(rows, a):
    selected = [r for r in rows if a in r["actions"]]
    years: Counter[str] = Counter()
    spaced, next_month = 0, {}
    for r in sorted(selected, key=lambda x: x["origin"]):
        years[r["origin"][:4]] += r["net"]
        t = date.fromisoformat(r["origin"])
        if t >= next_month.get(r["city"], t):
            spaced += r["net"]
            next_month[r["city"]] = add_months(t, 6)
    result = describe(selected)
    return {
        **result,
        "spaced": spaced,
        "by_year": dict(years),
        "drop_year": result["net"] - max([0, *years.values()]),
        **{
            name: {
                "n": sum(r["h"] == h for r in selected),
                "net": sum(r["net"] for r in selected if r["h"] == h),
            }
            for h, name in ((1, "to_down"), (-1, "to_up"))
        },
    }


def audit(seq, members, cal):
    rows = []
    eligible = 0
    for w in seq:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        for k in members:
            c = w["cities"][k]
            z = c["tailturn"]
            if not z:
                continue
            eligible += 1
            if not z["actions"]:
                continue
            h = c["forecast_sign"]["J"]
            ticks = [cal[add_months(t, j)][1][k] for j in range(1, 7)]
            f, y = c["forecast_pct"]["A"], c["observed_pct"]
            rows.append(
                {
                    "origin": w["origin"],
                    "issued": w["issued_on"],
                    "city": k,
                    "h": h,
                    "actions": z["actions"],
                    "month": w["reference_month"],
                    "net": -h * c["observed_sign"],
                    "adverse": adverse(ticks, h),
                    "delta": abs(-f / 2 - y) - abs(f - y),
                }
            )
    return {
        "ready": sum(w["tail_ready"] for w in seq),
        "eligible": eligible,
        "ledger": rows,
        **{a: summarize(rows, a) for a in "PBCD"},
    }
