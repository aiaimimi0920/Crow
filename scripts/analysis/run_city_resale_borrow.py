"""Audit local mortgage costs."""

import json
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from . import city_resale_borrow as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_regime import _verified
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-reclaim-20261214-v1.json"
PARENT_SHA = "53cf809914fbccdd7baafbf368850c871a286bc7f9f1bc97c16577255bc23240"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BORROW_PROTOCOL_20261214.md"
PROTOCOL_SHA = "034fec0db4a61e0a5b5dc9d48fb4393b3429d4c2a67b666697244ce5c1b4c857"


SOURCE = "docs/analysis/six-month/CITY_RESALE_BORROW_SOURCES_20261214.json"
SOURCE_SHA = "c231946d7458b7f4c58ed5ff5077d91272164c9ed6e071eb87db2edce12e1ad5"
EXTRACTOR = "scripts/analysis/city_resale_borrow_source.py"
BJ = timezone(timedelta(hours=8))


def interval(value):
    if value in ("NA", None, "0.0"):
        return None
    if not re.fullmatch(r"[1-9]\d?\.\d{1,2}", value):
        raise ValueError("invalid mortgage quote")
    center = int(Decimal(value) * 200)
    half = 1 if len(value.split(".")[1]) == 2 else 10
    return center - half, center + half


def change(value):
    if value in ("NA", None):
        return None
    if not re.fullmatch(r"(?:\d+\.\d|\(\d+\.\d\))", value):
        raise ValueError("invalid monthly change")
    return int(10 * Decimal(value.strip("()"))) * (-1 if value.startswith("(") else 1)


def reason(row, nation, prev, continuous):
    level = interval(row[0])
    diff = change(row[3])
    if not level or diff is None:
        return "missing"
    if row == nation:
        return "national_copy"
    if row == prev:
        return "repeat"
    if (
        continuous
        and prev
        and (old := interval(prev[0]))
        and (
            old[0] * (1999 + 2 * diff) > 2000 * level[1]
            or old[1] * (2001 + 2 * diff) < 2000 * level[0]
        )
    ):
        return "inconsistent"
    return None


def clock(r):
    code = r["id"]
    if not re.fullmatch("AP[0-9]{18}", code):
        raise ValueError("invalid credit report")
    dates = [
        date.fromisoformat(code[2:10]),
        date.fromisoformat(r["issued"]),
        date.fromisoformat(r["date"]),
    ]
    linked = datetime.fromtimestamp(r["stamp"] / 1000, BJ).date()
    if linked > dates[-1] + timedelta(days=31):
        raise ValueError("late mortgage link")
    for key in ("created", "modified"):
        stamp = datetime.fromisoformat(r[key])
        if stamp.utcoffset() != timedelta(hours=8):
            raise ValueError("unexpected document zone")
        dates.append(stamp.date())
    ready = max(linked, *dates)
    for k in ("pdf", "html"):
        stamp, digest = r[k]
        seen = datetime.fromisoformat(stamp)
        if (
            seen.utcoffset() != timedelta(hours=8)
            or seen.date() < ready
            or not re.fullmatch("[0-9a-f]{64}", digest)
        ):
            raise ValueError("invalid retrieval evidence")
    return str(ready)


def parse(reports, cities):
    book = {}
    rejected = []
    prev = {}
    last = None
    for r in reports:
        ready = clock(r)
        rows = r["rows"]
        if not rows:
            continue
        month = date.fromisoformat(r["month"] + "-01")
        if (last and (last >= month or book[str(last)[:7]]["ready"] >= ready)) or str(
            add_months(month, 1)
        ) > ready:
            raise ValueError("noncausal report order")
        if rows.keys() - cities - {"全国"} or any(
            len(row) != 5 for row in rows.values()
        ):
            raise ValueError("unexpected mortgage fields")
        nation = rows["全国"]
        continuous = add_months(month, -1) == last
        if reason(nation, None, prev.get("全国"), continuous):
            raise ValueError("invalid reference")
        quotes = {}
        for k, row in rows.items():
            if k == "全国":
                continue
            bad = reason(row, nation, prev.get(k), continuous)
            if bad:
                rejected.append([r["month"], k, bad])
                continue
            quotes[k] = {
                "local": change(row[3]),
                "market": change(nation[3]),
                "rate": interval(row[0]),
                "base": interval(nation[0]),
            }
        book[r["month"]] = {"ready": ready, "quotes": quotes}
        prev = rows
        last = month
    return book, rejected


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    cities = set().union(*(book[min(book)]["ticks"].keys() for book in books))
    reports = json.loads(_verified(ROOT / SOURCE, SOURCE_SHA))["reports"]
    data, rejected = parse(reports, cities)
    if (
        len(data) != 18
        or len(rejected) + sum(len(r["quotes"]) for r in data.values()) != 101
    ):
        raise ValueError("unexpected source coverage")
    views = ((books[0], data), (books[1], data))
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_borrow")
    out["sources"][SOURCE] = SOURCE_SHA
    out["code_sha256"][EXTRACTOR] = sha256((ROOT / EXTRACTOR).read_bytes()).hexdigest()
    out.update(offers=data, rejected=rejected)
    return out


if __name__ == "__main__":
    run(build)
