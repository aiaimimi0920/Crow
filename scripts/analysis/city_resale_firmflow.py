"""Test household retrenchment conditional on non-financial enterprise deposits."""

import csv
from collections import Counter
from datetime import date

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_resale_firmflow_source import FIELDS, LOANS, OUTPUT
from .city_resale_flatfill import history
from .city_resale_loadbridge import adverse
from .city_resale_loadlease import describe, first
from .city_resale_provinceflow import PROVINCE, signal
from .city_resale_provincesave import load, strict
from .city_resale_yearmean import update
from .run_city_regime import _verified

DIGEST = "13c8a17343db295a02717a30acd63903dfc8cb4f5c43153e9a179747c482c22a"


def attach(books, raw):
    rows = csv.DictReader(raw.decode().splitlines(), strict=True)
    if tuple(rows.fieldnames or ()) != FIELDS:
        raise ValueError("unexpected enterprise fields")
    pending = {
        (p, r["month"]): r for p, b in books.items() for r in b.values() if "d" in r
    }
    for row in rows:
        rec = pending.pop((row["province"], row["month"]), None)
        if (
            rec is None
            or row["sha256"] != (rec["file_hash"] or rec["article_hash"])
            or None in row
        ):
            raise ValueError("unmatched copy")
        e, f, label = int(row["deposits"]), int(row["loans"]), row["loan_label"]
        if min(e, f) <= 5 or label not in LOANS:
            raise ValueError("invalid sector data")
        rec.update(e=e, f=f, label=label)
        if rec["status"] == "ok" and (
            rec["d"] + e > rec["a"] + 15 or rec["household"] + f > rec["total"] + 15
        ):
            rec["status"] = "sector_excess"
    if pending:
        raise ValueError("missing enterprise rows")
    return books


def balances():
    return attach(load(), _verified(ROOT / OUTPUT, DIGEST))


def snapshot(book, origin, issued):
    info = signal(book, origin, issued)
    if info["state"] != "ok":
        return info
    end = date.fromisoformat(info["month"] + "-01")
    rows = [book[add_months(end, -i)] for i in range(16)]
    if len({r["label"] for r in rows}) != 1:
        return {"month": info["month"], "state": "label"}
    points = [rows[i] for i in (0, 3, 12, 15)]
    return {k: info[k] for k in ("state", "month", "last_day", "lag")} | {
        "saving": strict(points, "d", 1),
        "borrowing_less": strict(points, "household", -1),
        "annual": rows[0]["e"] + 10 < rows[12]["e"],
        "slowing": strict(points, "e", -1),
        "expanding": strict(points, "f", 1),
    }


def actions(old, bull, info):
    h = bull and info["state"] == "ok" and info["saving"] and info["borrowing_less"]
    b = h and info["annual"]
    on = (old or b, old, b, h and info["slowing"], h)
    return "".join(a for a, v in zip("PABCD", on, strict=True) if v)


def replay(seq, cal, prices, books, lag):
    tape = []
    for w in seq:
        history(cal, w, lag)
        at = w["issued_on"]
        sheet = prices[w["reference_month"]]
        if sheet["public_by_day"] > at:
            raise ValueError("future price")
        info = {p: snapshot(b, w["origin"], at) for p, b in books.items()}
        cities = {}
        for k, c in w["cities"].items():
            entry = info.get(PROVINCE.get(k), {"state": "outside"})
            bull = (
                c["forecast_sign"]["J"] > 0
                and min(sheet["ticks"]["resale"][k][:2]) > 1000
            )
            flags = actions("P" in c["flags"], bull, entry)
            r = update(c, flags)
            if r["forecast_pct"]["A"] != c["forecast_pct"]["P"]:
                raise ValueError("changed parent")
            cities[k] = r
        tape.append({**w, "firmflow": info, "cities": cities})
    return tape


def ledger(seq, members, cal):
    rows = []
    for w in seq:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        for k in members:
            c = w["cities"][k]
            if "D" not in c["flags"]:
                continue
            p = PROVINCE[k]
            info = w["firmflow"][p]
            f = c["forecast_pct"]
            y = c["observed_pct"]
            ticks = [cal[add_months(t, j)][1][k] for j in range(1, 7)]
            rows.append(
                {
                    "city": k,
                    "origin": w["origin"],
                    "issued": w["issued_on"],
                    "province": p,
                    "month": info["month"],
                    "flags": c["flags"],
                    "expanding": info["expanding"],
                    "incremental": f["P"] != f["A"],
                    "net": -c["observed_sign"],
                    "adverse": adverse(ticks, 1),
                    "delta": abs(f["D"] - y) - abs(f["J"] - y),
                }
            )
    return rows


def stress(rows):
    by_report: Counter[str] = Counter()
    next_month: dict[str, date] = {}
    spaced = 0
    for r in sorted(rows, key=lambda x: x["origin"]):
        by_report[r["province"] + r["month"]] += r["net"]
        m = date.fromisoformat(r["origin"]).replace(day=1)
        if m >= next_month.get(r["city"], m):
            spaced += r["net"]
            next_month[r["city"]] = add_months(m, 6)
    return {
        **describe(rows),
        "spaced": spaced,
        "reports": dict(by_report),
        "outside_hb": sum(r["net"] for r in rows if r["province"] != "湖北"),
        "outside_2019": sum(
            r["net"] for r in rows if not r["issued"].startswith("2019")
        ),
    }


def audit(rows):
    variants = {a: [r for r in rows if a in r["flags"]] for a in "BCD"}
    variants["P-A"] = [r for r in rows if r["incremental"]]
    for a in "BCD":
        variants[a + "F"] = [r for r in variants[a] if r["expanding"]]
    return {"ledger": rows, **{a: stress(v) for a, v in variants.items()}}


def combined(logs):
    rows = first(
        [r for seq in logs for r in seq if r["incremental"]],
        lambda r: (r["city"], r["month"]),
    )
    return {"ledger": rows, **stress(rows)}
