"""Diagnose follow-through trades after a record local move, without future prices."""

from collections import Counter
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from . import city_resale_bandbreak as base
from .city_direction import direction
from .city_fold_harness import project


def trigger(record, whole):
    if not record:
        return 0
    if whole:
        side, gap = record[0]
        return side if gap > 0 else 0
    return next((s for s in (-1, 1) if base.count(record, s) == 3), 0)


def latest(history, k, whole):
    for age, (m, records, previous) in enumerate(reversed(history[-3:])):
        record = records.get(k)
        if record is None:
            return None
        side = trigger(record, whole)
        if side:
            return m, age, side, record, previous[k]
    return None


def gap_open(columns, side, robust=False):
    for seq in columns:
        scale = 2 if robust else 1
        limit = 1000 * scale
        worst = prod(scale * v + (side if robust else 0) for v in seq)
        if side * (worst - limit ** len(seq)) >= 0:
            return False
    return True


def signal(history, k, whole, cal, bands, day):
    item = latest(history, k, whole)
    if not item:
        return None
    h, age, side, record, previous = item
    months = [add_months(h, i) for i in range(-12, age + 1)]
    if months[-1] != history[-1][0] or any(
        cal[m]["public_by_day"] > day for m in months
    ):
        raise ValueError("unavailable price path")
    cols = (
        [[cal[m]["ticks"][k][0] for m in months]]
        if whole
        else list(zip(*(bands[m][k] for m in months), strict=True))
    )
    if any(v is None for seq in cols for v in seq):
        raise ValueError("missing value after a complete release check")
    robust = min(d for _, d in (record[:1] if whole else record[1:])) > 1
    return {
        "h": str(h)[:7],
        "age": age,
        "side": side,
        "previous": previous,
        "open": gap_open(cols, side),
        "before": gap_open([seq[:12] for seq in cols], side),
        "robust": robust and gap_open(cols, side, True),
    }


def follows(item, ref, value):
    return bool(
        item
        and item["side"] == direction(value)
        and item["previous"][ref] == -item["side"]
    )


def decide(a, n, item, whole):
    f = dict.fromkeys(base.ARMS, a)
    f.update(N=n, P=n)
    if follows(whole, "A", a) and whole["open"]:
        f["D"] = -a / 2
    if follows(item, "N", n) and item["open"]:
        f["P"] = -n / 2
    if item and item["side"] == direction(a) and item["open"]:
        f["H"] = -a / 2
    if follows(item, "A", a):
        f["G"] = -a / 2
        if item["before"]:
            f["L"] = -a / 2
        if item["open"]:
            f["B"] = -a / 2
            if item["age"] == 0:
                f["C"] = -a / 2
            if item["robust"]:
                f["R"] = -a / 2
    return f


class Study:
    ARMS = base.ARMS
    PAIRS = base.PAIRS
    extra_checks = staticmethod(base.extra_checks)

    def __init__(self, parent):
        self.parent = parent

    def replay(self, windows, clock, book, ids, train):
        (stage, _, panels), (cal, bands) = book
        simple = windows is panels["current"]
        group = "market" + str(len(ids)) if simple else "joint"
        panel = self.parent[stage]["transfer" if simple else "results"][group]
        ledger = panel["all"]["audit"]["ledger"]
        rows = []
        history = []
        previous = {k: {"N": 0, "A": 0} for k in ids}
        for w, (t, prices) in zip(windows, ledger, strict=True):
            info = clock[t]
            m = date.fromisoformat(info["reference_month"] + "-01")
            day = info["issued_on"]
            if (
                w["origin"] != t
                or prices.keys() != w["cities"].keys()
                or (history and add_months(history[-1][0], 1) != m)
            ):
                raise ValueError("changed quote or panel")
            history.append((m, base.evidence(cal, bands, m, day, ids), previous))
            cells = {}
            for k, c in w["cities"].items():
                n, a = prices[k]
                if n != c["forecast_pct"]["N"]:
                    raise ValueError("unmatched original prediction")
                item, whole = (
                    signal(history, k, flag, cal, bands, day) for flag in (False, True)
                )
                f = decide(a, n, item, whole)
                cells[k] = {
                    **project(c, f),
                    "trap": item,
                    "issued": day,
                    "month": info["reference_month"],
                }
            rows.append({"origin": t, "cities": cells})
            previous = {
                k: {"N": direction(n), "A": direction(a)}
                for k, (n, a) in prices.items()
            }
        return rows

    @staticmethod
    def audit(rows):
        events = []
        last = {ref: {} for ref in "AN"}
        spaced = {ref: Counter(n=0, net=0) for ref in "AN"}
        states = {}
        for i, w in enumerate(rows):
            for k, c in w["cities"].items():
                p = c["forecast_sign"]
                gain = p["B"] * c["observed_sign"]
                for ref, counts in spaced.items():
                    if p["B"] != p[ref] and i - last[ref].get(k, -6) >= 6:
                        last[ref][k] = i
                        counts.update(n=1, net=gain)
                item = c.get("trap")
                if not item:
                    continue
                tag = ("up" if item["side"] == 1 else "down") + str(item["age"])
                bucket = states.setdefault(
                    tag, Counter(record=0, aligned=0, turn=0, open=0, net=0)
                )
                bucket.update(
                    record=1,
                    aligned=int(p["A"] == item["side"]),
                    turn=int(p["G"] != p["A"]),
                )
                if p["B"] != p["A"]:
                    bucket.update(open=1, net=gain)
                    events.append(
                        {
                            **item,
                            "city": k,
                            "origin": w["origin"],
                            "issued": c["issued"],
                            "gain": gain,
                        }
                    )
        return {"events": events, "spaced": spaced, "states": states}


def first(events):
    book = {}
    for e in sorted(events, key=lambda e: e["issued"]):
        book.setdefault((e["city"], e["h"]), e["gain"])
    return {"n": len(book), "net": sum(book.values())}
