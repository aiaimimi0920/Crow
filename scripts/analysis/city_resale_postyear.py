"""Compare annual income and seasonal pace without splicing parcel volumes."""

from datetime import date, timedelta

from src.analysis.six_month.contracts import add_months

from .city_resale_bankyear import outcomes
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_postflow import compare, rank, summarize
from .city_resale_votetwin import CLOCK


def ratios(now, previous, year, prior):
    if now[0] <= previous[1] or year[0] <= prior[1]:
        return None
    pace = [now[i] * prior[i] for i in (0, 1)] + [previous[i] * year[i] for i in (0, 1)]
    return {"ratios": [now + year, pace], "plain": now + previous}


def select(reports, origin, issue, delay):
    t = date.fromisoformat(origin).replace(day=1)
    cut = str(date.fromisoformat(issue) - timedelta(days=delay))
    for lag in (1, 2):
        m = add_months(t, -lag)
        stamp = str(m)[:7]
        dates = [str(add_months(m, -j))[:7] for j in (0, 1, 12, 13)]
        if stamp not in reports or reports[stamp]["ready"] >= cut:
            continue
        if m.month == 1 or any(
            d not in reports
            or reports[d]["ready"] >= cut
            or "revenue" not in reports[d]["units"]
            for d in dates
        ):
            return stamp, None, {}
        kind = "sent" if "sent" in reports[stamp]["units"] else "handled"
        data = {}
        for k in reports[stamp]["cities"]:
            rows = [reports[d]["cities"].get(k, {}) for d in dates]
            if all("revenue" in r for r in rows):
                v = ratios(*(r["revenue"] for r in rows))
                if v:
                    data[k] = v
        return stamp, kind, data
    return None, None, {}


def flags(k, pool, h):
    n = len(pool) - 1
    if n < 3:
        return ""
    v = pool[k]
    peers = [p for j, p in pool.items() if j != k]
    level, pace = [compare(r, [1] * 4, h) == 1 for r in v["ratios"]]
    votes = [rank(v["ratios"], p["ratios"], h) for p in peers]
    both = level and pace and 2 * sum(x[2] == 1 for x in votes) > n
    weak = 2 * sum(v["magnitude"] < p["magnitude"] for p in peers) > n
    return (
        ("P" if both and weak else "")
        + ("B" if both else "")
        + ("C" if pace and all(x[1] == 1 for x in votes) else "")
        + ("D" if all(compare(v["plain"], p["plain"], h) == 1 for p in peers) else "")
    )


def replay(g, cal, stage, reports, delay):
    tape = []
    for w in g["windows"]:
        end = history(cal, w, 2 if stage == "initial" else 1)[-1]
        m, kind, data = select(reports, w["origin"], w["issued_on"], delay)
        rows = {}
        if m:
            for h in (-1, 1):
                pool = {}
                for k, c in w["cities"].items():
                    if c["forecast_sign"]["A"] == h and (cal[end][1][k] - 1000) * h > 0:
                        rows[k] = {"month": m, "kind": kind, "actions": ""}
                        if k in data:
                            pool[k] = {
                                **data[k],
                                "magnitude": abs(c["forecast_pct"]["A"]),
                            }
                for k, v in pool.items():
                    rows[k].update(v, actions=flags(k, pool, h))
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def audit(z, prior, g, cal):
    summarize(z, g, cal)
    if set(z["rows"]) != set(prior["rows"]):
        raise ValueError("different panel dates")
    for t, rows in z["rows"].items():
        if {k: r["month"] for k, r in rows.items()} != {
            k: r["month"] for k, r in prior["rows"][t].items()
        }:
            raise ValueError("different issue or eligibility")
    for key, v in z["signal"].items():
        rows = z["audit"][key]["ledger"]
        old = prior["rows"]
        v["coverage"] = {}
        for a, b, name in (
            (True, True, "shared"),
            (False, True, "added"),
            (True, False, "lost"),
        ):
            pair = [
                r
                for r in rows
                if ("ratios" in old[r["origin"]][r["city"]]) == a
                and ("ratios" in r) == b
            ]
            v["coverage"][name] = [len(pair), sum(r["net"] == 1 for r in pair)]
        selected = [r for r in rows if "P" in r["actions"]]
        v["exclude"] = {
            label: outcomes(
                [
                    r
                    for r in selected
                    if (label == "year" or r["city"] != "杭州")
                    and (label == "city" or not r["month"].startswith("2024"))
                ]
            )
            for label in ("city", "year", "both")
        }
