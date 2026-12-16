"""Same-direction, same-release peer comparison for postal activity."""

from collections import defaultdict
from datetime import date, timedelta
from itertools import product
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_resale_bankyear import outcomes
from .city_resale_flatfill import history
from .city_resale_loadbridge import adverse
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def select(reports, origin, issue, delay):
    t = date.fromisoformat(origin).replace(day=1)
    cut = str(date.fromisoformat(issue) - timedelta(days=delay))
    for lag in (1, 2):
        m = add_months(t, -lag)
        key = str(m)[:7]
        r = reports.get(key)
        if not r or r["ready"] >= cut:
            continue
        prev = reports.get(str(add_months(m, -1))[:7])
        if (
            m.month == 1
            or not prev
            or prev["ready"] >= cut
            or not r["units"]
            or prev["units"].keys() != r["units"].keys()
        ):
            return key, None, {}
        kind = "sent" if "sent" in r["units"] else "handled"
        data = {}
        for k, now in r["cities"].items():
            old = prev["cities"].get(k, {})
            if all(
                a in old and a in now and now[a][0] > old[a][1]
                for a in (kind, "revenue")
            ):
                data[k] = [now[a] + old[a] for a in (kind, "revenue")]
        return key, kind, data
    return None, None, {}


def compare(a, b, h):
    # For A<0 we seek larger ratios. Endpoints are integers; touching is not enough.
    lo, hi, p, q = a
    x, y, u, v = b
    return h * (int(hi * v < x * p) - int(lo * u > y * q))


def rank(a, b, h):
    x, y = [compare(i, j, h) for i, j in zip(a, b, strict=True)]
    return x, y, x if x == y else 0


def decide(k, pool, h):
    n = len(pool) - 1
    if n < 3:
        return ""
    votes = [rank(pool[k], q, h) for j, q in pool.items() if j != k]
    vol, revenue, both = [v.count(1) for v in zip(*votes, strict=True)]
    return (
        ("P" if both == n else "")
        + ("B" if vol == n else "")
        + ("C" if revenue == n else "")
        + ("D" if 2 * both > n else "")
    )


def replay(g, cal, stage, reports, delay):
    tape = []
    for w in g["windows"]:
        end = history(cal, w, 2 if stage == "initial" else 1)[-1]
        m, kind, data = select(reports, w["origin"], w["issued_on"], delay)
        rows = {}
        if m:
            for h in (-1, 1):
                keys = [
                    k
                    for k, c in w["cities"].items()
                    if c["forecast_sign"]["A"] == h and (cal[end][1][k] - 1000) * h > 0
                ]
                pool = {k: data[k] for k in keys if k in data}
                for k in keys:
                    r = rows[k] = {"month": m, "kind": kind, "actions": ""}
                    if k in pool:
                        r.update(
                            ratios=pool[k],
                            actions=decide(k, pool, h),
                            peers=len(pool) - 1,
                        )
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def pairs(events, strict):
    monthly = defaultdict(list)
    for r in events:
        monthly[r["origin"], r["h"]].append(r)
    groups = []
    for (t, h), rows in sorted(monthly.items()):
        wrong = [r for r in rows if r["adverse" if strict else "net"] == 1]
        right = [r for r in rows if (r["safe"] if strict else r["net"] == -1)]
        if not wrong or not right:
            continue
        votes = []
        for a, b in product(wrong, right):
            d = int(a["size"] < b["size"]) - int(a["size"] > b["size"])
            votes.append((*rank(a["ratios"], b["ratios"], h), d))
        groups.append(
            {
                "origin": t,
                "h": h,
                "month": rows[0]["month"],
                "n": len(votes),
                "scores": [
                    [v.count(i) for i in (1, -1, 0)] for v in zip(*votes, strict=True)
                ],
            }
        )
    summary = []
    for j in range(4):
        col = [r["scores"][j] for r in groups]
        edges = [(a - b) / (a + b + c) for a, b, c in col]
        summary.append(
            {
                "counts": [sum(v[i] for v in col) for i in range(3)],
                "edge": mean(edges) if edges else None,
            }
        )
    return {"groups": groups, "rank": summary}


def summarize(z, g, cal):
    forecasts = {w["origin"]: w["cities"] for w in g["windows"]}
    combined = []
    for tag, q in z["signal"].items():
        seq = z["audit"][tag]["ledger"]
        for r in seq:
            if "ratios" not in r:
                continue
            t = date.fromisoformat(r["origin"]).replace(day=1)
            ticks = [cal[add_months(t, j)][1][r["city"]] for j in range(1, 7)]
            r["safe"] = adverse(ticks, -r["h"]) == 1
            r["size"] = abs(forecasts[r["origin"]][r["city"]]["forecast_pct"]["A"])
            combined.append(r)
        for key in ("sent", "handled"):
            rows = [r for r in seq if r["kind"] == key and "ratios" in r]
            q[key] = {
                "available": len(rows),
                "wrong": sum(r["net"] == 1 for r in rows),
                "robust_wrong": sum(r["adverse"] == 1 for r in rows),
                "actions": outcomes([r for r in rows if "P" in r["actions"]]),
            }
    z["pairs"] = {"all": pairs(combined, False), "strict": pairs(combined, True)}
