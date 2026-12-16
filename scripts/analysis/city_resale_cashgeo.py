"""Transfer the locked local cash-flow alert without changing any fitted forecast."""

import csv
from collections import Counter
from datetime import date

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_resale_cashgeo_source import FIELDS, KEYS, OUTPUT, REGIONS
from .city_resale_cashplace import action
from .city_resale_cashshift import flags, pair
from .city_resale_firmflow import snapshot, stress
from .city_resale_firmflow_source import LOANS
from .city_resale_flatfill import history
from .city_resale_yearmean import update
from .run_city_regime import _verified

DIGEST = "694089028520feac9b0a9b1539f247416c9a4d1196b5e133c29052183da5b3f6"
CITIES = {
    "江苏": ("徐州", "扬州", "无锡", "南京"),
    "福建": ("福州", "厦门"),
    "河北": ("石家庄", "唐山", "秦皇岛"),
}
REGION = {k: p for p, keys in CITIES.items() for k in keys}


def read(raw):
    records = csv.DictReader(raw.decode().splitlines(), strict=True)
    if tuple(records.fieldnames or ()) != FIELDS:
        raise ValueError("unexpected ledger fields")
    books: dict[str, dict] = {p: {} for p in REGIONS}
    for r in records:
        m = date.fromisoformat(r["month"] + "-01")
        book = books[r["province"]]
        days = [r[k] for k in ("listed", "dated", "link_day", "metadata_day") if r[k]]
        if (
            m in book
            or max(map(date.fromisoformat, days)).isoformat() != r["available"]
        ):
            raise ValueError("duplicate or misdated report")
        if not r["month"] < r["listed"][:7] or r["available"] >= r["taken"][:10]:
            raise ValueError("incorrect report clock")
        if r["status"] == "ok":
            a, d, e, total, h, f = [int(r[k]) for k in KEYS]
            if (
                min(a, d, e, total, h, f) <= 5
                or d + e > a + 15
                or h + f > total + 15
                or r["label"] not in LOANS
            ):
                raise ValueError("invalid balance")
            r.update(zip(KEYS, (a, d, e, total, h, f), strict=True))
        book[m] = {**r, "scope": "CNY"}
    months = {add_months(date(2015, 1, 1), i) for i in range(135)}
    if any(b.keys() != months for b in books.values()):
        raise ValueError("incomplete reports")
    return books


def load():
    return read(_verified(ROOT / OUTPUT, DIGEST))


def alert(book, w):
    t, at = w["origin"], w["issued_on"]
    latest = snapshot(book, t, at)
    checks = pair(book, t, at, latest)
    return {
        **checks,
        "current": latest,
        "ready": checks.get("prior", {}).get("state") == "ok",
    }


def replay(seq, cal, prices, books, lag):
    tape = []
    for w in seq:
        end = history(cal, w, lag)[-1]
        at = w["issued_on"]
        sheet = prices[w["reference_month"]]
        months = [add_months(end, j) for j in range(-5, 1)]
        if sheet["public_by_day"] > at:
            raise ValueError("premature price")
        info = {p: alert(b, w) for p, b in books.items()}
        cells = {}
        for k, c in w["cities"].items():
            old = "P" in c["flags"]
            bull = (
                k in REGION
                and c["forecast_sign"]["J"] > 0
                and min(sheet["ticks"]["resale"][k][:2]) > 1000
            )
            signal = info[REGION[k]] if k in REGION else {"latest": False}
            ticks = []
            if bull and signal["latest"]:
                if any(m not in cal or str(cal[m][0]) > at for m in months):
                    raise ValueError("unavailable price history")
                ticks = [cal[m][1][k] for m in months]
            r = update(c, flags(old, bull, signal, ticks))
            if r["forecast_pct"]["A"] != c["forecast_pct"]["P"] or (
                k not in REGION and r["forecast_pct"]["P"] != c["forecast_pct"]["P"]
            ):
                raise ValueError("different original")
            cells[k] = {**r, "geo_bull": bull}
        tape.append({**w, "cashgeo": info, "cities": cells})
    return tape


def describe(rows):
    by_province = {p: sum(r["net"] for r in rows if r["province"] == p) for p in CITIES}
    return {
        **stress(rows),
        "province_net": by_province,
        "drop_one": sum(by_province.values()) - max(by_province.values()),
        "rescued": sum(r["net"] > 0 for r in rows),
        "lost": sum(r["net"] < 0 for r in rows),
    }


def audit(seq, keys, cal):
    rows = []
    for w in seq:
        for k in keys:
            c = w["cities"][k]
            if not set(c["flags"]).intersection("CD"):
                continue
            p = REGION[k]
            rows.append(
                {
                    **action(w, k, cal),
                    "province": p,
                    "month": w["cashgeo"][p]["current"]["month"],
                    "flags": c["flags"],
                    "incremental": c["forecast_pct"]["P"] != c["forecast_pct"]["A"],
                }
            )
    variants = {a: [r for r in rows if a in r["flags"]] for a in "BCD"}
    variants["P-A"] = [r for r in rows if r["incremental"]]
    return {"ledger": rows, **{a: describe(group) for a, group in variants.items()}}


def regional(tape, p, rows):
    info = [w["cashgeo"][p] for w in tape]
    alarms = [r["current"]["month"] for r in info if r["both"]]
    return {
        "current_states": dict(Counter(r["current"]["state"] for r in info)),
        "ready": sum(r["ready"] for r in info),
        "alarms": alarms,
        "distinct": len(set(alarms)),
        "bull_ready": sum(
            w["cities"][k]["geo_bull"]
            for w in tape
            if w["cashgeo"][p]["ready"]
            for k in CITIES[p]
        ),
        "bull_alarm": sum(
            w["cities"][k]["geo_bull"]
            for w in tape
            if w["cashgeo"][p]["both"]
            for k in CITIES[p]
        ),
        "increment": describe(
            [r for r in rows if r["province"] == p and r["incremental"]]
        ),
    }
