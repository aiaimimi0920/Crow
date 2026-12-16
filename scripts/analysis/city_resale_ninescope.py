"""Ex-post resolution bounds, not a way to issue forecasts."""

from collections import defaultdict
from math import fsum

from .city_direction import direction
from .city_resale_flatfill import history

GROUPS = ("primary", "other48", "market16")
LEVELS = ("national", "local", "individual")


def frontier(cells):
    net = changed = 0
    errors = []
    for cell in cells.values():
        gain = sum(x for x, _ in cell)
        if gain > 0:
            net += gain
            changed += len(cell)
            errors.extend(d for _, d in cell)
    return {"net": net, "changed": changed, "delta": fsum(errors)}


def month(cities, members, prices, move):
    bins = {name: defaultdict(list) for name in LEVELS}
    for k in members:
        c = cities[k]
        f = c["forecast_pct"]["A"]
        if direction(f) != -move:
            continue
        if direction(-f / 2) != move:
            raise ValueError("coverage loss")
        y = c["observed_pct"]
        value = (direction(y) * move, abs(y + f / 2) - abs(y - f))
        bins["national"][0].append(value)
        bins["local"][direction(prices[k] - 1000)].append(value)
        bins["individual"][k].append(value)
    result = {k: frontier(v) for k, v in bins.items()}
    gains = [result[k]["net"] for k in LEVELS]
    if sorted(gains) != gains:
        raise ValueError("finer partition lost attainable gain")
    return {"eligible": len(bins["individual"]), **result}


def summarize(rows):
    out = {"months": len(rows), "eligible": sum(r["eligible"] for r in rows)}
    for level in LEVELS:
        values = [r[level] for r in rows]
        net = sum(q["net"] for q in values)
        out[level] = {
            "net": net,
            "drop": net - max((q["net"] for q in values), default=0),
            "positive_months": sum(q["net"] > 0 for q in values),
            "changed": sum(q["changed"] for q in values),
            "delta": fsum(q["delta"] for q in values),
        }
    return out


def audit(g, stage, cal, waves):
    availability = {}
    detail = {k: {} for k in GROUPS}
    for w in g["windows"]:
        t = w["origin"]
        if t[:4] < "2020":
            continue
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        ids = waves.get(t, {}).get("ids", [])
        scope = "full" if len(ids) == 4 else "short" if ids else "absent"
        availability[t] = {"ids": ids, "scope": scope}
        for k in GROUPS:
            detail[k][t] = {
                name: month(w["cities"], g["groups"][k], cal[m][1], move)
                for name, move in (("rise", 1), ("fall", -1))
            }
    summary = {}
    for key, data in detail.items():
        stats = summary[key] = {}
        for era in ("early", "late"):
            for scope in ("full", "short", "absent"):
                times = [
                    t
                    for t in data
                    if (t[:4] < "2022") == (era == "early")
                    and availability[t]["scope"] == scope
                ]
                for sample in ("all", "outside"):
                    kept = [
                        t
                        for t in times
                        if sample == "all" or not "2021-01" <= t[:7] <= "2021-11"
                    ]
                    stats[f"{era}_{scope}_{sample}"] = {
                        name: summarize([data[t][name] for t in kept])
                        for name in ("rise", "fall")
                    }
    baseline = {
        k: {
            tag: {a: g["results"][k][tag]["scores"][a] for a in "JA"}
            for tag in ("all", "recent")
        }
        for k in GROUPS
    }
    return {
        "availability": availability,
        "baseline": baseline,
        "detail": detail,
        "summary": summary,
        "checks": {"oracle_only": False},
    }
