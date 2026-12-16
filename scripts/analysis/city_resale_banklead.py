"""Separate deposit catch-up from outright credit deceleration."""

from collections import Counter
from datetime import date, timedelta
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from .city_resale_bankbook import votes
from .city_resale_bankyear import outcomes
from .city_resale_cashgeo import REGION
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_provinceflow import PROVINCE
from .city_resale_votetwin import CLOCK

GEO = PROVINCE | REGION


def flags(v, h):
    r, y, l, s = v
    if not h or r != -h:
        return ""
    return (
        ("P" if l == s == y == h else "")
        + ("B" if l == s == h else "")
        + ("C" if y == h else "")
        + ("D" if l == s == -h else "")
    )


def snapshot(book, t, issued, delay, household):
    days = timedelta(days=delay)
    cutoff = str(issued - days)

    def seen(m):
        return m in book and book[m]["available"] < cutoff

    end = next((q for j in (1, 2) if seen(q := add_months(t, -j))), None)
    if not end:
        return {"state": "unavailable"}
    result = {"month": str(end)[:7]}
    points = [add_months(end, -j) for j in (0, 12, 24)]
    if any(points[-1] < cut <= end for cut in (date(2023, 1, 1), date(2025, 1, 1))):
        return dict(result, state="break")
    if not all(map(seen, points)):
        return dict(result, state="missing")
    rows = [book[m] for m in points]
    if any(r["status"] != "ok" for r in rows):
        return dict(result, state="invalid")
    if len({r["scope"] for r in rows}) != 1:
        return dict(result, state="currency")

    # Convert hundredths to tenths exactly, so the half-step is 0.05 yi.
    def amounts(key):
        return [Fraction(r[key], 10) for r in rows]

    l, d = ("household", "d") if household else ("total", "a")
    latest = date.fromisoformat(max(r["available"] for r in rows)) + days
    return dict(
        result,
        state="ready",
        latest=str(latest),
        scope=rows[0]["scope"],
        ratio_votes=votes(amounts(l), amounts(d)),
    )


def replay(g, cal, stage, *, city=None, provinces=None, delay=0, household=False):
    tape = []
    for w in g["windows"]:
        t = w["origin"]
        rows = {}
        if city is not None:
            rows = {k: dict(r) for k, r in city.get(t, {}).items()}
        else:
            m = history(cal, w, 2 if stage == "initial" else 1)[-1]
            at = date.fromisoformat(w["issued_on"])
            month = date.fromisoformat(t).replace(day=1)
            bank = {
                p: snapshot(b, month, at, delay, household)
                for p, b in provinces.items()
            }
            for k, c in w["cities"].items():
                if k in GEO and c["forecast_sign"]["A"] * (cal[m][1][k] - 1000) > 0:
                    rows[k] = dict(bank[GEO[k]], province=GEO[k])
        for k, r in rows.items():
            r["actions"] = flags(
                r.get("ratio_votes", [0] * 4), w["cities"][k]["forecast_sign"]["A"]
            )
        tape.append(
            {
                **{key: w[key] for key in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def outside(row):
    t = row["origin"][:7]
    return not (
        "2017-09" <= t <= "2018-08"
        or "2020-12" <= t <= "2021-11"
        or row.get("annual", {}).get("suspect", False)
    )


def groups(rows):
    by_report = Counter()
    for r in rows:
        by_report[r.get("province", r["city"]), r["month"], r["h"]] += r["net"]
    wins = sum(v > 0 for v in by_report.values())
    losses = sum(v < 0 for v in by_report.values())
    return {
        "groups": len(by_report),
        "wins": wins,
        "losses": losses,
        "net": wins - losses,
    }


def summarize(z):
    all_rows = []
    for tag, q in z["signal"].items():
        rows = z["audit"][tag]["ledger"]
        all_rows.extend(rows)
        active = [r for r in rows if "P" in r["actions"]]
        clean = [r for r in active if outside(r)]
        q["outside"] = outcomes(clean)
        q["groups"] = groups(active)
        q["outside_groups"] = groups(clean)
        q["ready"] = outcomes([r for r in rows if "ratio_votes" in r])
        q["cities"] = {
            k: outcomes([r for r in active if r["city"] == k])
            for k in sorted({r["city"] for r in rows})
        }
    for key, seq in (
        ("pooled", all_rows),
        ("outside_pooled", filter(outside, all_rows)),
    ):
        selected = list(seq)
        z[key] = {a: groups([r for r in selected if a in r["actions"]]) for a in "PBCD"}
