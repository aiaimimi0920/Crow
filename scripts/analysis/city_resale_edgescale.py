"""Keep the sign and amplitude experiments separate on three-month cancellations."""

from collections import defaultdict
from datetime import date
from math import fsum, prod
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import scores
from .city_resale_edgecast import outside
from .city_resale_flatfill import history
from .city_resale_loadbridge import adverse
from .city_resale_tailturn import summarize
from .city_resale_votetwin import CLOCK


def plan(value, ticks, others):
    h = direction(value)
    if not h or sum(ticks[-3:]) != 3000 or not any(x != 1000 for x in ticks[-3:]):
        return None
    scale = median(map(abs, others)) / 2
    vote = direction(median(others))
    flip = vote == -h and adverse(ticks, h) > 0
    b = h * max(abs(value), scale)
    return {
        "vote": vote,
        "floor": scale,
        "P": -value / 2 if flip else value,
        "B": b,
        "C": b if vote == h else value,
        "D": h * max(abs(value), 0.3),
    }


def replay(g, cal, lag):
    keys = set(g["groups"]["other48"])
    out = []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        months = [add_months(m, j) for j in range(-5, 1)]
        ready = i >= 19 and all(
            q in cal and w["cities"].keys() <= cal[q][1].keys() for q in months
        )
        if ready and max(str(cal[q][0]) for q in months) > w["issued_on"]:
            raise ValueError("unpublished scale")
        data = {k: [cal[q][1][k] for q in months] for k in w["cities"]} if ready else {}
        pace = {k: (prod(data[k]) - 10**18) / 10**16 for k in keys} if ready else {}
        cells = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NLJA"}
            a = f["A"]
            z = (
                plan(a, data[k], [v for j, v in pace.items() if k != j])
                if ready
                else None
            )
            f.update({b: z[b] if z else a for b in "PBCD"})
            signs = {b: direction(x) for b, x in f.items()}
            if any(signs[b] != signs["A"] for b in "BCD") or bool(signs["P"]) != bool(
                signs["A"]
            ):
                raise ValueError("changed coverage or scale sign")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
                "scale": z,
                "ticks": data[k] if z else None,
            }
        out.append({**{x: w[x] for x in CLOCK}, "cities": cells})
    return out


def affected(seq, keys, cal):
    rows = []
    for w in seq:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        for k in keys:
            c = w["cities"][k]
            if not c["scale"]:
                continue
            f = c["forecast_pct"]
            h = c["forecast_sign"]["A"]
            y = c["observed_pct"]
            targets = [cal[add_months(t, j)][1][k] for j in range(1, 7)]
            if abs((prod(targets) - 10**18) / 10**16 - y) > 1e-10:
                raise ValueError("unmatched scale target")
            rows.append(
                {
                    "city": k,
                    "origin": w["origin"],
                    "issued": w["issued_on"],
                    "ticks": c["ticks"],
                    "actions": "P" if f["A"] != f["P"] else "",
                    "h": h,
                    "net": -h * c["observed_sign"],
                    "adverse": adverse(targets, h),
                    "delta": abs(f["P"] - y) - abs(f["A"] - y),
                    "correct": h == c["observed_sign"],
                    "truth": y,
                    "A": f["A"],
                    **c["scale"],
                }
            )
    return rows


def cost(r, arm):
    return abs(r["truth"] - r[arm]) - abs(r["truth"] - r["A"])


def changes(rows, arm):
    active = [r for r in rows if r[arm] != r["A"]]
    years = defaultdict(list)
    for r in active:
        years[r["origin"][:4]].append(cost(r, arm))
    totals = sorted([0, 0, *(fsum(v) for v in years.values())])
    return {
        "n": len(active),
        "delta": fsum(totals),
        "drop_two": fsum(totals[2:]),
        "miss_n": sum(not r["correct"] for r in active),
        "miss_delta": fsum(cost(r, arm) for r in active if not r["correct"]),
        "hit_delta": fsum(cost(r, arm) for r in active if r["correct"]),
    }


def study(seq, keys, cal):
    ledger = affected(seq, keys, cal)
    out = {"ledger": ledger}
    for tag, windows in (
        ("all", seq),
        ("recent", seq[-70:]),
        ("outside", [w for w in seq if outside(w["origin"])]),
    ):
        dates = {w["origin"] for w in windows}
        rows = [r for r in ledger if r["origin"] in dates]
        cells = [w["cities"][k] for w in windows for k in keys]
        stats = {a: scores(cells, a) for a in "JAPBCD"}
        z = out[tag] = {
            "n": len(cells),
            "scores": stats,
            "P": summarize(rows, "P"),
            **{a: changes(rows, a) for a in "BCD"},
        }
        for a in "PBCD":
            if abs(
                z[a]["delta"] / len(cells) + stats["A"]["mae_pp"] - stats[a]["mae_pp"]
            ) > 1e-10 or stats[a]["hits"] - stats["A"]["hits"] != z[a].get("net", 0):
                raise ValueError("unmatched incremental score")
    return out
