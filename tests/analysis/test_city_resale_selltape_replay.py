"""Independent reconstruction of signals, changed calls, coverage and loss."""

import pytest

from tests.analysis.test_city_resale_dealtime_replay import LAST as PARENT
from tests.analysis.test_city_resale_dealtime_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    extend,
    ix,
    load,
    outcomes,
    tables,
    verify_stats,
)

LAST = "city-resale-selltape-20261216-v1.json"
SHA = "ce0fb39f73b9f8c58645de110e7509350497f3eb7960cfbde3e1d89564033f51"

import csv
import os
from collections import defaultdict
from datetime import date
from hashlib import sha256
from pathlib import Path

from tests.analysis.test_city_resale_sellpair_replay import articles

FILE = "docs/analysis/six-month/CITY_RESALE_SELLTAPE_SOURCES_20261216.csv"


def copies(doc):
    data = (ROOT.parents[1] / FILE).read_bytes()
    assert sha256(data).hexdigest() == doc["sources"][FILE]
    return list(csv.DictReader(data.decode().splitlines()))


def body(cache, r, ext):
    from lxml.html import fromstring

    raw = (Path(os.environ[cache]) / (r["id"] + ext)).read_bytes()
    assert sha256(raw).hexdigest() == r["sha256"]
    tree = fromstring(
        raw.decode(
            "utf8" if b"utf-8" in raw[:500].lower() else "gb18030", errors="replace"
        )
    )
    assert (
        date.fromisoformat(r["published"]).strftime("%Y年%m月%d日")
        in tree.text_content()
    )
    return "".join(tree.xpath('//*[@class="left_zw"]')[0].text_content().split())


@pytest.mark.skipif(
    not all(os.getenv(k) for k in ("CROW_REPRICE_CACHE", "CROW_DEALTIME_CACHE")),
    reason="needs both collections",
)
def test_articles_and_vintages():
    doc = load(LAST, SHA)
    old = {}
    for rows in articles(doc, "ASKTURN").values():
        for r in rows:
            text = body("CROW_REPRICE_CACHE", r, ".article")
            assert r["anchor"] in text and r["volume_anchor"] in text
            old[r["id"]] = text
    for r in copies(doc):
        text = body("CROW_DEALTIME_CACHE", r, ".shtml")
        assert r["anchor"] in text and r["turnover"] in text
        if r["id"] in old:
            assert text == old[r["id"]]


def rebuild(doc, dates):
    grouped = defaultdict(list)
    for m, rows in articles(doc, "ASKTURN").items():
        for r in rows:
            if r["period"] != "L":
                grouped[m, r["city"]].append(r)
    closes = {}
    for r in copies(doc):
        t = min(q for q in dates if q > r["published"])
        closes[ix(t), r["city"]] = r
    signals = {}
    for m, k in grouped.keys() | closes.keys():
        t = next(q for q in dates if ix(q) == m)
        rs = grouped[m, k]
        directions = {int(r["quote"]) for r in rs}
        volume = {int(r["volume"]) for r in rs if r["volume"]}
        b = next(iter(volume)) if len(volume) == 1 and directions == volume else 0
        row = closes.get((m, k))
        d = int(row["seller"]) if row else 0
        c = (
            d
            if row and row["volume"] == row["seller"] and ix(row["month"]) == m - 1
            else 0
        )
        p = int(b + c > 0) - int(b + c < 0)
        if b or d:
            signals.setdefault(t, {"rows": {}})["rows"][k] = {
                "articles": [r["id"] for r in rs],
                "duration": row and row["id"],
                "signals": [p, b, c, d],
            }
    return signals


def check(doc, panel, signals, read):
    dates, prices = tables(read)
    extend(doc, dates, prices)
    for stage, g in panel.items():
        z = doc["publication_proxy"][stage]
        moves = {}
        for w in g["windows"]:
            t = w["origin"]
            for k, r in signals.get(t, {"rows": {}})["rows"].items():
                f = w["cities"][k]["forecast_pct"]["A"]
                flags = "".join(
                    a for i, a in enumerate("PBCD") if r["signals"][i] * f < 0
                )
                moves.setdefault(t, {})[k] = {"actions": flags}
        assert z["rows"] == moves
        verify_stats(z, g, outcomes(stage, g, prices, dates), moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_same_story():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    signals = rebuild(doc, [w["origin"] for w in panel["initial"]["windows"]])
    assert signals == doc["signals"]
    check(doc, panel, signals, read)
