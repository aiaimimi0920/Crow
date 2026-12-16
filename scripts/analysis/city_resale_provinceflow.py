"""Provincial household lending and city resale-price changes, at issuance."""

import csv
from collections import Counter
from datetime import date
from fractions import Fraction

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired
from .run_city_regime import _verified

MANIFEST = "docs/analysis/six-month/CITY_RESALE_PROVINCEFLOW_SOURCES_20261215.csv"
DIGEST = "3908a90870cc47ad7508a9474f50842bd28dc7e160909ca851f2d0427dc3a48f"
CITIES = {
    "湖北": ("武汉", "宜昌", "襄阳"),
    "浙江": ("温州", "杭州", "宁波"),
    "湖南": ("长沙", "岳阳", "常德"),
}
PROVINCE = {k: p for p, cities in CITIES.items() for k in cities}
ARMS = "PACQLRHID"
PAIRS = tuple(a + "-B" for a in ARMS) + (
    "P-N",
    "P-K",
    "P-J",
    "P-A",
    "P-C",
    "P-Q",
    "P-L",
)


def read():
    rows = csv.DictReader(
        _verified(ROOT / MANIFEST, DIGEST).decode().splitlines(), strict=True
    )
    books = {p: {} for p in CITIES}
    for r in rows:
        m = date.fromisoformat(r["month"] + "-01")
        book = books[r["province"]]
        if (
            m in book
            or max(r[k] for k in ("listed", "dated", "link_day", "metadata_day"))
            != r["available"]
        ):
            raise ValueError("invalid publication ledger")
        if not r["month"] < r["available"][:7] or r["available"] >= r["taken"][:10]:
            raise ValueError("invalid release clock")
        if r["status"] == "ok":
            loan, total = int(r["household"]), int(r["total"])
            if not 0 < loan < total:
                raise ValueError("impossible balances")
            r.update(household=loan, total=total)
        book[m] = r
    if any(len(b) != 135 for b in books.values()):
        raise ValueError("missing reports")
    return books


def acceleration(points, ratio):
    def bound(sign):
        total = 0
        for w, r in zip((1, -1, -1, 1), points, strict=True):
            x = 2 * r["household"] + sign * w
            total += w * (Fraction(x, 2 * r["total"] - sign * w) if ratio else x)
        return total

    return int(bound(-1) > 0) - int(bound(1) < 0)


def trend(book, end, issued):
    start = add_months(end, -15)
    if any(start < cut <= end for cut in (date(2023, 1, 1), date(2025, 1, 1))):
        return {"state": "scope"}
    months = [add_months(start, i) for i in range(16)]
    if any(m not in book or book[m]["available"] >= issued for m in months):
        return {"state": "gap"}
    records = [book[m] for m in months]
    if any(r["status"] != "ok" for r in records):
        return {"state": "invalid"}
    if len({r["scope"] for r in records}) != 1:
        return {"state": "currency"}
    points = [records[i] for i in (0, 3, 12, 15)]
    c, q = (acceleration(points, ratio) for ratio in (False, True))
    return {
        "state": "ok",
        "C": c,
        "Q": q,
        "joint": c if c == q else 0,
        "last_day": max(r["available"] for r in records),
    }


def signal(book, origin, issued):
    month = date.fromisoformat(origin).replace(day=1)
    for lag in (1, 2):
        end = add_months(month, -lag)
        if end in book and book[end]["available"] < issued:
            info = trend(book, end, issued)
            info.update(month=str(end)[:7], lag=lag)
            if info["state"] == "ok":
                info["prior"] = trend(book, add_months(end, -1), issued).get("joint")
            return info
    return {"state": "stale"}


def price_vote(ticks):
    x, y, z = ticks
    delta = 2 * z - x - y
    return int(delta > 2) - int(delta < -2)


def decide(b, info, vote):
    p = dict.fromkeys(ARMS, b)
    if not b or info["state"] != "ok":
        return p
    joint = info["joint"]
    local = b * vote < 0
    both = local and joint == vote
    flags = {
        "P": both,
        "A": joint * b < 0,
        "C": local and info["C"] == vote,
        "Q": local and info["Q"] == vote,
        "L": local,
        "R": both and info["prior"] == vote,
        "I": both and b < 0,
        "D": both and b > 0,
    }
    for a, on in flags.items():
        if on:
            p[a] = -b / 2
    if both:
        p["H"] = b / 2
    return p


def replay(rows, cal, books, prior):
    events = {(e["origin"], e["city"]): e for e in prior}
    seq, ledger, log = [], [], []
    if len(events) != len(prior):
        raise ValueError("duplicate baseline")
    for w in rows:
        t, at = w["origin"], w["issued_on"]
        reports = {p: signal(book, t, at) for p, book in books.items()}
        log.append({"origin": t, "issued": at, "reports": reports})
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            e = events.pop((t, k), None)
            if e and (e["j"] != f["J"] or e["issued"] != at):
                raise ValueError("different baseline origin")
            b = e["forecast"]["B"] if e else f["J"]
            p = dict.fromkeys(ARMS, b)
            if k in PROVINCE:
                info = reports[PROVINCE[k]]
                if info["state"] == "ok":
                    m = date.fromisoformat(w["reference_month"] + "-01")
                    ticks = prices(cal, m, k, 3, at)
                    vote = price_vote(ticks)
                    p = decide(b, info, vote)
                    ledger.append(
                        {
                            "origin": t,
                            "city": k,
                            "month": info["month"],
                            "ticks": ticks,
                            "b": b,
                            "vote": vote,
                            "joint": info["joint"],
                            "changed": "".join(a for a in ARMS if p[a] != b),
                            "truth": c["observed_sign"],
                        }
                    )
            cells[k] = project(c, {**p, "B": b, **{a: f[a] for a in "NJK"}})
        seq.append({**w, "cities": cells})
    if events:
        raise ValueError("unmatched baseline")
    return seq, ledger, log


def audit(seq, ledger):
    by_region = {}
    for prov, group in CITIES.items():
        pool = [c for w in seq for k, c in w["cities"].items() if k in group]
        seen = [x for x in ledger if x["city"] in group]
        scores = Counter()
        for x in seen:
            if "A" in x["changed"]:
                scores[x["month"]] += x["joint"] * x["truth"]
        by_region[prov] = {
            **paired(pool, "P", "B"),
            "eligible": len(seen),
            "report_months": len({x["month"] for x in seen}),
            "trigger_months": len({x["month"] for x in seen if "P" in x["changed"]}),
            "opposite_months": len(scores),
            "batch_ceiling": sum(max(x, 0) for x in scores.values()),
        }
    return by_region
