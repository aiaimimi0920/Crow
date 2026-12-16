"""Report-implied entry into resale eligibility, distinct from actual listings."""

import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from statistics import mean

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK
from .run_city_regime import _verified

SHEET = "docs/analysis/six-month/CITY_RESALE_DEEDOPEN_SOURCES_20261216.json"
DIGEST = "7a5fc22d700f0db9c79fb2d7d150e75298332467bfeac3618615cd03bc58426e"
GROUPS = ("primary", "other48", "market16")


def records(doc):
    rows = json.loads(_verified(ROOT / SHEET, DIGEST))
    doc["sources"][SHEET] = DIGEST
    seen = set()
    for r in rows:
        day = date.fromisoformat(r["posted"])
        stamp = datetime.fromisoformat(r["retrieved"])
        link = re.fullmatch(
            r"https://www\.chinanews\.com\.cn/(?:cj|house)/(\d{4})/(\d\d-\d\d)/\d{7,8}\.shtml",
            r["url"],
        )
        n = r["years"]
        key = (r["city"], n == 0)
        if (
            not link
            or date.fromisoformat("-".join(link.groups())) > day
            or stamp.utcoffset() != timedelta(hours=8)
            or stamp.date() < day
            or not re.fullmatch("[a-f0-9]{64}", r["sha256"])
            or not r["marker"]
            or not r["scope"]
            or type(n) is not int
            or n not in (0, 2, 3, 4, 5)
            or r["kind"] not in (("resale", "house") if n else ("relief",))
            or key in seen
        ):
            raise ValueError("invalid or duplicate eligibility report")
        seen.add(key)
    return rows


def timing(r, windows, delay):
    known = date.fromisoformat(r["posted"]) + timedelta(days=delay)
    m = date.fromisoformat(r["month"] + "-01")
    anchor = add_months(m, 12 * r["years"])
    for w in windows:
        if date.fromisoformat(w["issued_on"]) <= known:
            continue
        t = date.fromisoformat(w["origin"]).replace(day=1)
        if not r["years"]:
            if add_months(t, 6) >= m:
                yield w["origin"], "C"
                return
        else:
            for a, offset in (("P", -1), ("B", -6), ("D", 2)):
                if t == add_months(anchor, offset):
                    yield w["origin"], a


def replay(g, items, delay):
    plan = defaultdict(dict)
    for r in items:
        for t, a in timing(r, g["windows"], delay):
            cities = plan[t].setdefault(a, {})
            if r["city"] in cities:
                raise ValueError("repeated exposure")
            cities[r["city"]] = r["kind"]
    tape = []
    for w in g["windows"]:
        t = w["origin"]
        flags = defaultdict(str)
        for arm, places in plan.get(t, {}).items():
            for city in places:
                if w["cities"][city]["forecast_sign"]["A"] > 0:
                    flags[city] += arm
        rows = {
            k: {"actions": "".join(a for a in "PBCD" if a in v)}
            for k, v in flags.items()
        }
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape, dict(plan)


def peers(cells, members, exposed, k):
    value = cells[k]["forecast_pct"]["A"]
    return sorted(
        (
            c
            for c in members
            if c not in exposed
            and cells[c]["forecast_sign"]["A"] == cells[k]["forecast_sign"]["A"]
        ),
        key=lambda c: (abs(cells[c]["forecast_pct"]["A"] - value), c),
    )[:3]


def comparison(w, members, exposed, k):
    cells = w["cities"]
    near = peers(cells, members, exposed, k)
    v = cells[k]["forecast_pct"]["A"]
    y = cells[k]["observed_pct"]
    diff = None
    if len(near) == 3:
        diff = (
            y
            - v
            - mean(
                cells[c]["observed_pct"] - cells[c]["forecast_pct"]["A"] for c in near
            )
        )
    return {
        "city": k,
        "origin": w["origin"],
        "kind": exposed[k],
        "forecast": v,
        "target": y,
        "controls": near,
        "gap": diff,
        "net": -cells[k]["observed_sign"] if v > 0 else 0,
    }


def stats(rows):
    gaps = [r["gap"] for r in rows if r["gap"] is not None]
    return {
        "n": len(rows),
        "flips": sum(r["forecast"] > 0 for r in rows),
        "net": sum(r["net"] for r in rows),
        "matched": len(gaps),
        "negative": sum(v < 0 for v in gaps),
        "mean": mean(gaps) if gaps else None,
    }


def diagnose(g, z, plan):
    evidence = {}
    for key in GROUPS:
        members = g["groups"][key]
        events = {a: [] for a in "PBCD"}
        for w in g["windows"]:
            for a, cities in plan.get(w["origin"], {}).items():
                for k in sorted(cities):
                    if k in members:
                        events[a].append(comparison(w, members, cities, k))
        paired = set.intersection(
            *({r["city"] for r in events[a] if r["gap"] is not None} for a in "PBD")
        )
        out = evidence[key] = {}
        for a, rows in events.items():
            summary = stats(rows)
            if summary["net"] != z["audit"][key][a]["net"]:
                raise ValueError("unmatched exposure payoff")
            out[a] = {"all": summary, "rows": rows}
            if a != "C":
                out[a]["resale"] = stats([r for r in rows if r["kind"] == "resale"])
                out[a]["common"] = stats([r for r in rows if r["city"] in paired])
    z["exposure"] = evidence
