"""Bound a mortgage-turn warning under shared missing disclosure scenarios."""

import csv
import re
from datetime import date, datetime, timedelta
from itertools import product
from math import fsum

from .city_direction import direction
from .city_resale_landentry import GROUPS, labels
from .city_resale_sectorjoint import draft, scores
from .city_resale_whmix import month

FIELDS = ["period", "activity", "orders", "published", "retrieved", "sha256", "url"]
PERIODS = (
    "2012-12",
    "2013-01",
    "2013-02",
    "2013-03",
    "2017-03",
    "2017-04",
    "2017-05",
    "2017-06",
)
SCENARIOS = {
    "observed": {},
    **{
        f"{a}{b}": {"2012-12": bool(a), "2013-01": bool(b)}
        for a, b in product(range(2), repeat=2)
    },
}


def parse(raw):
    rows = csv.DictReader(raw.decode().splitlines(), strict=True)
    if rows.fieldnames != FIELDS:
        raise ValueError("unexpected early source fields")
    data = {}
    for m, row in zip(PERIODS, rows, strict=True):
        if None in row or None in row.values() or row["period"] != m:
            raise ValueError("unexpected early period")
        stamp = datetime.fromisoformat(row["retrieved"])
        d = date.fromisoformat(row["published"])
        if not (
            re.fullmatch(
                r"https://www\.stats\.gov\.cn/sj/zxfb/202302/t20230203_\d{7}\.html",
                row["url"],
            )
            and re.fullmatch("[0-9a-f]{64}", row["sha256"])
            and stamp.utcoffset() == timedelta(hours=8)
            and m <= str(d)[:7] <= month(m + "-01", 1)
            and str(d) < "2023-02-03" <= str(stamp.date())
        ):
            raise ValueError("unexpected early release")
        state = row["activity"]
        if (state == "empty") != (m == PERIODS[0]) or (state == "qualitative") != (
            m == PERIODS[1]
        ):
            raise ValueError("changed disclosure gaps")
        if state not in (
            "below",
            "unlisted",
            "qualitative",
            "empty",
        ) or not re.fullmatch("" if state == "empty" else r"\d\d\.\d", row["orders"]):
            raise ValueError("unexpected activity or orders")
        data[m] = {
            "below": None if m in PERIODS[:2] else state == "below",
            "orders": int(row["orders"].replace(".", "")) if row["orders"] else None,
            "paired": str(d),
            "strict": "2023-02-03",
            "retrieved": str(stamp.date()),
        }
    return data


def flags(prev, now, orders):
    if orders is None:
        raise ValueError("no current order index")
    if now is None or prev is None:
        return None
    if orders <= 500 or not now:
        return ""
    return "PW" if prev is False else "W"


def schedule(tape, periods, book):
    events = {}
    if set(periods) != {"2012Q4", "2017Q1", "2019Q3", "2021Q1"}:
        raise ValueError("review mortgage quarters")
    issued = {t: d for t, d, _ in tape}
    for quarter, dates in periods.items():
        for t in dates:
            p, m = month(t, -2), month(t, -1)
            a, b = book[p], book[m]
            at = max(a["paired"], b["paired"])
            if at >= issued[t] or min(a["retrieved"], b["retrieved"]) <= issued[t]:
                raise ValueError("review disclosure clock")
            decisions = {}
            for key, assumed in SCENARIOS.items():
                prev = assumed.get(p, a["below"])
                now = assumed.get(m, b["below"])
                decisions[key] = flags(prev, now, b["orders"])
            events[t] = {
                "quarter": quarter,
                "issued": issued[t],
                "available": at,
                "strict_visible": max(a["strict"], b["strict"]) < issued[t],
                "previous": a["below"],
                "current": b["below"],
                "orders": b["orders"],
                "actions": decisions,
            }
    return events


def summarize(tape, truth, keys, events, original):
    if scores(tape, truth, keys) != original:
        raise ValueError("changed baseline")
    months = {}
    for t, _, cells in tape:
        if t not in events:
            continue
        batch = [
            (cells[k]["cap"], truth[t, k])
            for k in keys
            if direction(cells[k]["cap"]) > 0
        ]
        if any(direction(-x / 2) != -1 for x, _ in batch):
            raise ValueError("lost coverage")
        months[t] = {
            "changes": len(batch),
            "net": -sum(direction(y) for _, y in batch),
            "loss": fsum(abs(-x / 2 - y) - abs(x - y) for x, y in batch),
        }
    ref = original["scores"]

    def outcome(key, arm):
        active = [t for t in months if arm in (events[t]["actions"][key] or "")]
        quarters = {events[t]["quarter"] for t in months}
        gains = {
            q: sum(months[t]["net"] for t in active if events[t]["quarter"] == q)
            for q in sorted(quarters)
        }
        delta = fsum(months[t]["loss"] for t in active) / original["n"]
        net = sum(gains.values())
        result = {
            "active": active,
            "by_quarter": gains,
            "net": net,
            "changes": sum(months[t]["changes"] for t in active),
            "hits": ref["cap"]["hits"] + net,
            "coverage": ref["cap"]["coverage"],
            "mae": ref["cap"]["mae"] + delta,
        }
        if arm == "P":
            # Fold only changes negative calls, hence its contribution is disjoint.
            result.update(
                joint_hits=ref["fold"]["hits"] + net,
                joint_mae=ref["fold"]["mae"] + delta,
            )
        return result

    cases = {key: {a: outcome(key, a) for a in "PW"} for key in SCENARIOS}
    p = cases["observed"]["P"]
    if (
        p["joint_hits"] != ref["joint"]["hits"]
        or abs(p["joint_mae"] - ref["joint"]["mae"]) > 1e-11
    ):
        raise ValueError("different joint forecast")
    return {"n": original["n"], "months": months, "cases": cases}


def replay(panel, old, cal, parent, book, loans, span, mirror, early):
    results = {}
    for s, g in panel.items():
        tape, periods = draft(s, g, old[s], cal, book, loans, span[s], mirror[s])
        events = schedule(tape, periods, {**book, **early})
        truth = {j: v[0] for j, v in labels(g["windows"], cal).items()}
        r = results[s] = {"timeline": events, "checks": {"independent": False}}
        for group in GROUPS:
            batch = tape if group == "primary" else tape[19:]
            q = r[group] = summarize(
                batch, truth, g["groups"][group], events, parent[s][group]["all"]
            )
            gains = q["cases"]["observed"]["P"]["by_quarter"]
            r["checks"][group] = (
                sum(x > 0 for x in gains.values()) > 1
                and sum(x for k, x in gains.items() if k != "2021Q1") > 0
                and all(a["P"]["net"] > 0 for a in q["cases"].values())
            )
    return results
