"""Match local resale activity with new-home selling time, keeping two distinct clocks."""

import json
from datetime import date, datetime

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_resale_cashplace import action
from .city_resale_demandclock import bounds
from .city_resale_drainpair_source import OUTPUT, PROTOCOL_SHA
from .city_resale_firmflow import stress
from .city_resale_flatfill import history
from .city_resale_stockyear import latest, valid
from .city_resale_yearmean import update
from .run_city_regime import _verified
from .run_city_resale_borrow import BJ, clock
from .run_city_resale_demandclock import inventory
from .run_city_resale_monthly import SOURCE, SOURCE_SHA, parse
from .run_city_resale_monthpair import history as sales
from .run_city_resale_stockyear import inputs

DIGEST = "6fc08c3e29256553e3d5070d730c479f2b14e8014d919b2f99b286c53fc4901f"


def join(reports, cycles, resale, new):
    panels = {}
    for r in reports:
        if not r["created"] or r["status"] != "matched":
            continue
        m = r["month"]
        if m not in cycles:
            continue
        a, b = cycles[m], resale[m]
        if a["ready"] != b["ready"] or a["ready"] != clock(r):
            raise ValueError("unmatched dates")
        if a["vendor"] != r["vendor"]:
            continue
        rows = {}
        for k, v in b["cities"].items():
            if k not in a["cities"]:
                continue
            fresh = new.get(m, {}).get("cities", {}).get(k)
            rates = [v["mom"], v["yoy"]]
            both = None
            if fresh and fresh["vendor"] == r["vendor"]:
                if new[m]["ready"] != a["ready"] or fresh["used"] != rates:
                    raise ValueError("different same-report comparator")
                both = fresh["new"]
            rows[k] = {"used": rates, "new": both, "longer": a["cities"][k][0] > 1}
        panels[m] = {"ready": a["ready"], "id": r["id"], "cities": rows}
    return panels


def monthly(doc, books):
    reports = json.loads(_verified(ROOT / SOURCE, SOURCE_SHA))["reports"]
    index = {r["id"]: r for r in reports}
    allowed = set().union(*(book[min(book)]["ticks"].keys() for book in books))
    resale, _ = parse(reports, allowed)
    new, _ = sales(doc, books)
    original, _ = inventory(doc, books)
    cycles = {
        m: {**z, "cities": {k: v[4] for k, v in z["cities"].items()}}
        for m, z in original.items()
    }
    facts = json.loads(_verified(ROOT / OUTPUT, DIGEST))
    stamp = datetime.fromisoformat(facts["extracted"])
    if (
        facts["protocol"] != PROTOCOL_SHA
        or facts["catalog"] != SOURCE_SHA
        or stamp.tzinfo != BJ
    ):
        raise ValueError("unmatched absorption source")
    for item in facts["reports"]:
        r = index[item["id"]]
        m = item["month"]
        if (
            item["sha256"] != r["pdf"][1]
            or datetime.fromisoformat(r["pdf"][0]) > stamp
            or not item["rows"].keys() <= allowed
            or r.get("month", m) != m
            or m in cycles
        ):
            raise ValueError("mismatched legacy report")
        if not r["created"]:
            continue
        cycles[m] = {
            "ready": clock(r),
            "vendor": item["vendor"],
            "cities": {k: bounds(v[1]) for k, v in item["rows"].items()},
        }
    return join(reports, cycles, resale, new), facts["extracted"]


def weekly(doc):
    records, _ = inputs(doc)
    boc = {}
    for name in ("PULSE", "CLOSE"):
        path = f"docs/analysis/six-month/CITY_RESALE_{name}_SOURCES_20261214.json"
        data = json.loads(_verified(ROOT / path, doc["sources"][path]))
        if data["fields"][2:] != ["daily_sqm", "mom_tenths", "yoy_tenths"]:
            raise ValueError("wrong daily units")
        for r in data["reports"]:
            if r["status"] == "candidate":
                boc[r["id"]] = r
    out = []
    for z in records:
        if z["source"] != "BOC":
            continue
        f = boc[z["code"]]
        if z["sha256"] != f["pdf"][1] or z["ready"] < f["visible"]:
            raise ValueError("unmatched weekly edition")
        out.append({**z, "daily": f["rows"]})
    return out


def weekly_pair(reports, t):
    first, last = (latest(reports, d) for d in (add_months(t, -1), t))
    if not first or not last or first["vendor"] != last["vendor"]:
        return None
    gap = (date.fromisoformat(last["cover"]) - date.fromisoformat(first["cover"])).days
    if not 21 <= gap <= 42:
        return None
    rows = {}
    for k, x in last["daily"].items():
        if (
            k not in first["cities"]
            or k not in last["cities"]
            or None in x[2:]
            or x[2] <= 0
        ):
            continue
        old, now = first["cities"][k], last["cities"][k]
        if valid(old, "BOC") and valid(now, "BOC"):
            rows[k] = {
                "used": x[3:],
                "longer": now[2] - old[2] > 1,
                "months": [old[2], now[2]],
            }
    return {"codes": [first["code"], last["code"]], "gap": gap, "cities": rows}


def observed(panels, t):
    m = str(add_months(t.replace(day=1), -2))[:7]
    r = panels.get(m)
    return r if r and r["ready"] < str(t) else None


def decide(bull, whole, week):
    if not bull:
        return ""
    actions = ""
    if whole and max(whole["used"]) < 0:
        actions = "B"
        if whole["longer"]:
            actions = "PB"
            if whole["new"] and max(whole["new"]) < 0:
                actions += "C"
    if week and week["longer"] and max(week["used"]) < 0:
        actions += "D"
    return actions


def replay(seq, cal, lag, panels, weekly_reports):
    tape = []
    for w in seq:
        history(cal, w, lag)
        t = date.fromisoformat(w["origin"])
        if t.day != 12 or str(t) > w["issued_on"]:
            raise ValueError("bad issue day")
        month, week = observed(panels, t), weekly_pair(weekly_reports, t)
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            old = f["A"] != f["J"]
            act = decide(
                not old and f["J"] > 0,
                month and month["cities"].get(k),
                week and week["cities"].get(k),
            )
            r = update(c, "PABCD" if old else act)
            if r["forecast_pct"]["A"] != f["A"]:
                raise ValueError("changed historical candidate")
            cells[k] = dict(r, drain_actions=act)
        tape.append({**w, "cities": cells, "drain_month": month, "drain_week": week})
    return tape


def summarize(rows, arm):
    moves = [r for r in rows if arm in r["actions"]]
    return {
        **stress(moves),
        "rescued": sum(r["net"] == 1 for r in moves),
        "lost": sum(r["net"] == -1 for r in moves),
        "without_pair": sum(
            r["net"] for r in moves if r["city"] not in ("杭州", "南京")
        ),
        "without_discovery": sum(
            r["net"] for r in moves if r["origin"][:7] != "2021-09"
        ),
    }


def audit(seq, keys, cal):
    rows = []
    for w in seq:
        for k in keys:
            c = w["cities"][k]
            for label in ("drain_month", "drain_week"):
                report = w[label]
                if not report or k not in report["cities"]:
                    continue
                acts = c["drain_actions"]
                arm = "PBC" if label == "drain_month" else "D"
                rows.append(
                    {
                        **action(w, k, cal),
                        "province": label,
                        "month": report["id"]
                        if label == "drain_month"
                        else report["codes"][1],
                        "eligible": c["forecast_pct"]["A"]
                        == c["forecast_pct"]["J"]
                        > 0,
                        "source": label,
                        "actions": "".join(a for a in acts if a in arm),
                        "values": report["cities"][k],
                    }
                )
    return {"ledger": rows, **{a: summarize(rows, a) for a in "PBCD"}}
