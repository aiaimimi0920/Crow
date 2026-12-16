"""Pair seasonal changes in transaction values with independently dated local counts."""

import json
from datetime import date, timedelta

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_gtv_source import SHEET
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK
from .run_city_regime import _verified

SHA = "a840d960b5f506a9d1337cd3a487f7351b723d880c1a3cb5e76e1bed01f88442"


def sources(doc):
    data = json.loads(_verified(ROOT / SHEET, SHA))
    doc["sources"][SHEET] = SHA
    for key, r in data["quarters"].items():
        v = r["values"]
        prev = str(int(key[:4]) - 1) + key[4:]
        if prev in data["quarters"]:
            prior = data["quarters"][prev]["values"]
            if any(v[k][1] != prior[k][0] for k in ("network", "lianjia")):
                raise ValueError("basis revision")
        if abs(sum(v[k][0] for k in ("network", "lianjia")) - v["existing"][0]) > 1:
            raise ValueError("inconsistent channel sum")
    first = min(
        v["retrieved"] for name in ("local", "quarters") for v in data[name].values()
    )
    return data, first


def released(r, delay):
    return str(date.fromisoformat(r["listed"][:10]) + timedelta(days=delay))


def schedule(data, delay):
    events = []
    for q, r in data["quarters"].items():
        v = r["values"]
        day = released(r, delay)
        lj, network = [direction(v[k][0] - v[k][1]) for k in ("lianjia", "network")]
        both = lj if lj == network else 0
        total = direction(v["existing"][1])
        events.append((day, q, "D", None, total))
        events.append((day, q, "C", None, both))
        local = data["local"].get(q)
        if not local:
            continue
        printed = released(local, delay)
        for k, row in local["cities"].items():
            s = direction(row["yoy"])
            events.append((printed, q, "B", k, s))
            events.append((max(day, printed), q, "P", k, s if s == both else 0))
    return sorted(events)


def replay(g, data, delay):
    events = schedule(data, delay)
    tape = []
    start = ""
    for w in g["windows"]:
        at = w["issued_on"]
        if start >= at:
            raise ValueError("unsorted release clock")
        news = [x for x in events if start <= x[0] < at]
        start = at
        rows = {}
        for k, c in w["cities"].items():
            votes = {}
            for _, q, arm, city, s in news:
                if city not in (None, k):
                    continue
                if arm in votes:
                    raise ValueError("overlapping disclosures")
                votes[arm] = s
            h = c["forecast_sign"]["A"]
            actions = "".join(a for a in "PBCD" if votes.get(a, 0) * h < 0)
            if actions:
                rows[k] = {"actions": actions}
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
                "news": [list(x) for x in news],
            }
        )
    return tape


def snapshot(book, at):
    months = {}
    for t, record in book.items():
        if t > at:
            continue
        base = date.fromisoformat(t).replace(day=1)
        for i, bounds in enumerate(record["units"], 1):
            if bounds:
                key = add_months(base, -i)
                low, high = months.get(key, bounds)
                months[key] = [min(low, bounds[0]), max(high, bounds[1])]
    return months


def quarter(months, m):
    dates = [add_months(m, -i) for i in range(3)]
    if not all(d in months for d in dates):
        return None
    return [sum(months[d][i] for d in dates) for i in range(2)]


def reconcile(book, data):
    archives = {t: snapshot(book, t) for t in sorted(book) if t >= "2022"}
    out = {}
    for q, r in data["local"].items():
        m = date(int(q[:4]), 3 * int(q[-1]), 1)
        row = r["cities"]["北京"]
        before = [t for t in archives if t < r["listed"]]
        seen = archives[before[-1]]
        a = quarter(seen, m)
        b = quarter(seen, add_months(m, -12))
        n = row["units"]
        out[q] = {
            "first": next((t for t in before if quarter(archives[t], m)), None),
            "units": a,
            "prior": b,
            "difference": [n - a[1], n - a[0]] if n and a else None,
            "vote": int(a[0] > b[1]) - int(a[1] < b[0]) if a and b else None,
        }
    return out


def by_report(tape, keys):
    out = {}
    for w in tape:
        news = {a: (q, s) for _, q, a, k, s in w["news"] if k is None}
        if not news:
            continue
        q, sign = news["D"]
        split = news["C"][1] == 0
        changed = [
            w["cities"][k]
            for k in keys
            if "D" in w["rows"].get(k, {}).get("actions", "")
        ]
        out[q] = {
            "origin": w["origin"],
            "split": split,
            "n": len(changed),
            "net": sum(sign * c["observed_sign"] for c in changed),
        }
    return out
