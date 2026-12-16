"""Within-city record moves in resale size bands, with separate settlement."""

from collections import Counter
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from . import city_resale_dualorigin as union
from .city_direction import direction
from .city_fold_harness import project

ARMS = "NABCDGHLPR"
PAIRS = (
    tuple(a + "-N" for a in ARMS[1:])
    + tuple(a + "-A" for a in ARMS[2:])
    + tuple("B-" + a for a in ARMS[3:])
)


def gaps(ticks):
    if len(ticks) != 13 or any(len(row) != 4 for row in ticks):
        raise ValueError("need thirteen months and four series")
    if any(v is None for row in ticks for v in row):
        return None

    def gap(values):
        now = values[-1]
        sign = direction(now - 1000)
        return sign, min(sign * (now - v) for v in values[:-1])

    return [gap(column) for column in zip(*ticks, strict=True)]


def evidence(cal, bands, m, day, keys):
    months = [add_months(m, i) for i in range(-12, 1)]
    if months[0] < min(cal):
        return {}
    if any(cal[h]["public_by_day"] > day for h in months):
        raise ValueError("unpublished monthly table")
    return {
        k: gaps([[cal[h]["ticks"][k][0], *bands[h][k]] for h in months]) for k in keys
    }


def count(record, side):
    if not record or not side:
        return 0
    return sum(s == side and gap > 0 for s, gap in record[1:])


def decide(a, n, record, last):
    f = dict.fromkeys(ARMS, a)
    f.update(N=n, P=n)
    if not record:
        return f
    if count(record, -direction(n)) == 3:
        f["P"] = -n / 2
    side = -direction(a)
    if not side:
        return f
    votes = count(record, side)
    whole = record[0][0] == side and record[0][1] > 0
    tests = {
        "B": votes == 3,
        "C": votes >= 2,
        "D": whole,
        "G": all(s == side for s, _ in record[1:]),
        "H": votes == 3 and min(d for _, d in record[1:]) > 1,
        "L": count(last, side) == 3,
        "R": votes == 3 and not whole,
    }
    f.update({k: -a / 2 for k, yes in tests.items() if yes})
    return f


def replay(windows, clock, book, ids, train):
    data, (prior, bands) = book
    cal = prior[0][0]
    base = union.replay(windows, clock, (data, prior), ids, train)
    rows = []
    for w in base:
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        day = info["issued_on"]
        if (
            add_months(
                date.fromisoformat(t).replace(day=1), -2 if data[0] == "initial" else -1
            )
            != m
        ):
            raise ValueError("different quote month")
        now = evidence(cal, bands, m, day, ids)
        last = evidence(cal, bands, add_months(m, -1), day, ids)
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            record = now.get(k)
            calls = decide(f["B"], f["N"], record, last.get(k))
            cells[k] = {
                **project(c, calls),
                "record": record,
                "month": info["reference_month"],
                "issued": day,
            }
        rows.append({"origin": t, "cities": cells})
    return rows


def audit(rows):
    events = []
    eligible = 0
    spaced = {q: Counter(n=0, net=0) for q in "AN"}
    last = {q: {} for q in spaced}
    ledger = []
    for i, w in enumerate(rows):
        prices = {}
        for k, c in w["cities"].items():
            eligible += int(bool(c.get("record")))
            p = c["forecast_sign"]
            f = c["forecast_pct"]
            prices[k] = [f["N"], f["A"]]
            for ref, sample in spaced.items():
                if p["B"] != p[ref] and i - last[ref].get(k, -6) >= 6:
                    last[ref][k] = i
                    sample.update(n=1, net=p["B"] * c["observed_sign"])
            if p["B"] != p["A"]:
                events.append(
                    {
                        "origin": w["origin"],
                        "city": k,
                        "month": c["month"],
                        "issued": c["issued"],
                        "record": c["record"],
                        "whole": p["D"] == p["B"],
                        "side": p["B"],
                        "gain": p["B"] * c["observed_sign"],
                    }
                )
        ledger.append([w["origin"], prices])
    return {"eligible": eligible, "events": events, "spaced": spaced, "ledger": ledger}


def extra_checks(stats, transfer, checks):
    for name, panel in {**stats, **transfer}.items():
        full = panel["all"]
        for ref in "AN":
            pair = "B-" + ref
            checks[name + "_" + ref] = all(
                p["pairs"][pair]["net"] > 0
                and p["pairs"][pair]["mae_delta_pp"] <= 0
                and p["scores"]["B"]["coverage"] >= p["scores"][ref]["coverage"]
                for p in (full, panel["recent"])
            )
            checks[name + "_" + ref + "_stable"] = (
                full["audit"]["spaced"][ref]["net"] > 0
                and min(v[pair] for v in full["omit_year"].values()) > 0
                and all(
                    v[pair]["hit_delta_pp"][0] > 0 for v in full["intervals"].values()
                )
            )
        checks[name + "_controls"] = all(
            full["pairs"]["B-" + k]["net"] > 0 for k in ARMS[3:]
        )
    return {}


def settle(events, cal):
    """Only invoked after the two replay paths and their checks have finished."""
    out = Counter(
        n=0, net=0, whole=0, whole_net=0, up=0, up_net=0, following=0, early=0, late=0
    )
    for e in events:
        m = date.fromisoformat(e["month"] + "-01")
        t = date.fromisoformat(e["origin"]).replace(day=1)

        def aligned(base, length, e=e):
            values = [
                cal[add_months(base, i)]["ticks"][e["city"]][0]
                for i in range(1, length + 1)
            ]
            return int(e["side"] * (prod(values) - 1000**length) > 0)

        if aligned(t, 6) != int(e["gain"] == 1):
            raise ValueError("inconsistent six-month direction")
        e["legs"] = [aligned(m, 1), aligned(t, 3), aligned(add_months(t, 3), 3)]
        up = int(e["side"] > 0)
        out.update(
            n=1,
            net=e["gain"],
            whole=int(e["whole"]),
            whole_net=e["gain"] * e["whole"],
            up=up,
            up_net=e["gain"] * up,
            following=e["legs"][0],
            early=e["legs"][1],
            late=e["legs"][2],
        )
    return out


def first(events):
    book = {}
    for e in sorted(events, key=lambda e: e["issued"]):
        book.setdefault((e["city"], e["month"]), e["gain"])
    return {"n": len(book), "net": sum(book.values())}
