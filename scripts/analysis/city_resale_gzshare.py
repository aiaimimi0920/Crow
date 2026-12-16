"""Dated Guangzhou resale contract shares; never infer an omitted bin."""

from collections import Counter
from datetime import date, timedelta

from src.analysis.six_month.contracts import add_months

from .city_resale_bankyear import outcomes
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK

CITY = "广州"
PATTERNS = {"P": "-+++", "B": "+++"}


def classify(shares, pattern):
    suffix = shares[-len(pattern) :]
    if suffix == pattern:
        return "trigger"
    if all(a in (b, "?") for a, b in zip(suffix, pattern, strict=True)):
        return "unknown"
    return "no"


def evidence(reports, month, issued, delay, loose):
    r = reports.get(month)
    if not r:
        return {"source": "absent"}
    if date.fromisoformat(r["published"]) + timedelta(days=delay) >= date.fromisoformat(
        issued
    ):
        return {"source": "late"}
    if not loose and not r["explicit"]:
        return {"source": "window"}
    return {"source": "used", "shares": r["shares"], "bp": r["bp"]}


def flags(info):
    if info["source"] != "used":
        return ""
    actions = "".join(
        k for k, p in PATTERNS.items() if classify(info["shares"], p) == "trigger"
    )
    if info["bp"]:
        count, area = info["bp"]
        # Adjacent inclusive half-unit intervals touch: no strict rise.
        actions += ("C" if area > count + 1 else "") + ("D" if count > 0 else "")
    return actions


def replay(g, cal, stage, reports, delay, loose):
    tape = []
    for w in g["windows"]:
        end = history(cal, w, 2 if stage == "initial" else 1)[-1]
        m = str(add_months(date.fromisoformat(w["origin"]).replace(day=1), -1))[:7]
        rows = {}
        if "2022-04" <= m <= "2026-03":
            c = w["cities"][CITY]
            if c["forecast_sign"]["A"] < 0 and cal[end][1][CITY] < 1000:
                info = evidence(reports, m, w["issued_on"], delay, loose)
                rows[CITY] = dict(info, month=m, actions=flags(info))
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def bounds(rows, arm, allow_missing):
    fixed = sum(r["net"] for r in rows if arm in r["actions"])
    possible = [
        r["net"]
        for r in rows
        if (allow_missing or r["source"] == "used")
        and classify(r.get("shares", "????"), PATTERNS[arm]) == "unknown"
    ]
    return {
        "uncertain": len(possible),
        "net": [
            fixed + sum(min(x, 0) for x in possible),
            fixed + sum(max(x, 0) for x in possible),
        ],
    }


def placebo(g, cal, stage, origins):
    results = {}
    for w in g["windows"]:
        if w["origin"] not in origins:
            continue
        end = history(cal, w, 2 if stage == "initial" else 1)[-1]
        by_group = results[w["origin"]] = {}
        for tag in ("primary", "other48", "market16"):
            signs = [
                w["cities"][k]["observed_sign"]
                for k in g["groups"][tag]
                if k != CITY
                and w["cities"][k]["forecast_sign"]["A"] < 0
                and cal[end][1][k] < 1000
            ]
            by_group[tag] = [signs.count(i) for i in (-1, 0, 1)]
    return results


def diagnostics(z, g, cal, stage):
    rows = z["audit"]["other48"]["ledger"]
    used = [r for r in rows if r["source"] == "used"]
    audit = z["share_audit"] = {
        "sources": dict(Counter(r["source"] for r in rows)),
        "known": [sum(r["shares"][j] != "?" for r in used) for j in range(4)],
        "complete": sum("?" not in r["shares"] for r in used),
        "paired": sum(r["bp"] is not None for r in used),
    }
    for arm in PATTERNS:
        moves = [r for r in used if arm in r["actions"]]
        audit[arm] = {
            "pre_discovery": outcomes(
                [r for r in moves if not "2025-12" <= r["origin"][:7] <= "2026-02"]
            ),
            "volume_up": outcomes([r for r in moves if "D" in r["actions"]]),
            "partial": bounds(rows, arm, False),
            "missing": bounds(rows, arm, True),
            "placebo": placebo(g, cal, stage, {r["origin"] for r in moves}),
        }
