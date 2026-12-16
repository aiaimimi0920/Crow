"""Recheck funding with precisely dated monthly counts and bounded inverse ratios."""

import json
from datetime import date

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_resale_bankyear import outcomes
from .city_resale_bjhalf import compare, counts, same
from .run_city_regime import _verified

SHEET = "docs/analysis/six-month/CITY_RESALE_FUNDFILL_SOURCES_20261216.json"
DIGEST = "0e1b0641233ff1508a8e4fcc4d23e98e7c8f7d826093db0e1e6dadb282cd92a5"


def articles(doc):
    records = json.loads(_verified(ROOT / SHEET, DIGEST))
    if len({r["month"] for r in records.values()}) != 12:
        raise ValueError("unexpected registration article set")
    doc["sources"][SHEET] = DIGEST
    return {r["month"]: r for r in records.values()}


def inverse(units, change):
    center = 2000 + 2 * change
    if center <= 1 or units <= 0:
        raise ValueError("invalid inverse comparison")
    low = (2000 * units + center) // (center + 1)
    high = (2000 * units) // (center - 1)
    if low > high:
        raise ValueError("no integer compatible with printed rate")
    return [low, high]


def extend(t, base, records, strict):
    at = date.fromisoformat(t).replace(day=1)
    months = [add_months(at, j) for j in (-1, -2)]
    pair = []
    active = []
    for m, old in zip(months, base["units"], strict=True):
        key = str(m)[:7]
        note = records.get(key)
        if note and note["published"] < t:
            if key == "2016-10" or note["published"] < str(add_months(m, 1)):
                raise ValueError("quarantined or partial month")
            active.append(key)
            values = [*(old or []), note["units"]]
            pair.append([min(values), max(values)])
        else:
            pair.append(old)
    x, y = pair
    key = str(months[0])[:7]
    check = None
    state = None
    if (
        strict
        and key in active
        and x[0] == x[1]
        and records[key]["permille"] is not None
    ):
        check = inverse(x[0], records[key]["permille"])
        if not y:
            y = check
            state = "derived"
        elif max(y[0], check[0]) > min(y[1], check[1]):
            y = None
            state = "conflict"
        else:
            state = "compatible"
    ds = compare(x, counts(months[0]), y, counts(months[1])) if x and y else None
    level = 0
    if x and t > "2012-07-13":
        level = int(x[0] > 15000) - int(x[1] < 10000)
    return {
        "units": [x, y],
        "daily": ds,
        "change": same(ds) if ds else 0,
        "level": level,
        "active": active,
        "check": check,
        "state": state,
    }


def changes(z, old):
    def chosen(q):
        return {
            r["origin"]: r
            for r in q["audit"]["primary"]["ledger"]
            if "P" in r["actions"]
        }

    a, b = chosen(z), chosen(old)
    z["difference"] = {}
    for k, x, y in (("added", a, b), ("removed", b, a)):
        keys = sorted(x.keys() - y.keys())
        z["difference"][k] = {
            "months": keys,
            "all": outcomes([x[t] for t in keys]),
            "purged": outcomes(
                [x[t] for t in keys if not "2016-08" <= t[:7] <= "2018-05"]
            ),
        }
