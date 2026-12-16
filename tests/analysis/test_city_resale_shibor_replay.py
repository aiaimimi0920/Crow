"""Independent reconstruction of signals, changed calls, coverage and loss."""

import pytest

from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_pacefade_replay import LAST as PARENT
from tests.analysis.test_city_resale_pacefade_replay import SHA as PARENT_SHA

LAST = "city-resale-shibor-20261216-v1.json"
SHA = "b2d14ff4aaadbead8cd45f695c44c076df300ea3e81e5c362f437770a349ad44"

import csv
import json
import os
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from tests.analysis.test_city_resale_fanbrake_replay import context
from tests.analysis.test_city_resale_pacefade_replay import paths

META = "docs/analysis/six-month/CITY_RESALE_SHIBOR_SOURCES_20261216.csv"
RATES = "docs/analysis/six-month/CITY_RESALE_SHIBOR_DAILY_20261216.csv"


def lines(doc, key):
    raw = (ROOT.parents[1] / key).read_bytes()
    assert sha256(raw).hexdigest() == doc["sources"][key]
    return list(csv.DictReader(raw.decode().splitlines()))


def daily(doc):
    return {
        r["day"]: [int(r[k]) for k in ("week", "quarter", "year")]
        for r in lines(doc, RATES)
    }


@pytest.mark.skipif(
    not os.getenv("CROW_SHIBOR_CACHE") or not (ROOT / LAST).exists(),
    reason="needs original rate pages and receipt",
)
def test_rebuild_daily_rates():
    from lxml.html import fromstring

    cache = Path(os.environ["CROW_SHIBOR_CACHE"])
    doc = load(LAST, SHA)
    pages = lines(doc, META)
    raw = {}
    for r in pages:
        f = cache / r["file"]
        data = f.read_bytes()
        assert sha256(data).hexdigest() == r["sha256"]
        assert (cache / (f.name + ".url")).read_text(encoding="utf-8") == r["url"]
        if f.name == "definition.html":
            assert r["url"] == "https://www.chinamoney.com.cn/chinese/bkshibor/"
            text = "".join(fromstring(data.decode()).text_content().split())
            assert "11:00对外发布" in text and "每个交易日" in text and "无担保" in text
        else:
            uri = urlparse(r["url"])
            assert uri.netloc == "datacenter-web.eastmoney.com"
            q = parse_qs(uri.query)
            assert q["reportName"] == ["RPT_IMP_INTRESTRATEN"]
            i, p = f.stem.split("-")
            assert q["pageNumber"] == [p] and q["pageSize"] == ["500"]
            assert (
                i in q["filter"][0]
                and "2011-01-01" in q["filter"][0]
                and "2026-04-30" in q["filter"][0]
            )
            obj = json.loads(data, parse_float=Decimal)
            assert (
                obj["success"]
                and obj["code"] == 0
                and obj["result"]["count"] == 3823
                and obj["result"]["pages"] == 8
            )
            raw[i, int(p)] = obj["result"]["data"]
    assert len(raw) == 24 and len(pages) == 25
    rates = daily(doc)
    for col, (i, period, item) in enumerate(
        [
            ("101", "1周(1W)", "EMM00166253"),
            ("203", "3月(3M)", "EMM00166256"),
            ("301", "1年(1Y)", "EMM00166259"),
        ]
    ):
        rows = [r for p in range(1, 9) for r in raw[i, p]][::-1]
        assert [x["REPORT_DATE"] for x in rows] == [
            s + " 00:00:00" for s in sorted(rates)
        ]
        for j, r in enumerate(rows):
            assert [
                r[k]
                for k in (
                    "MARKET_CODE",
                    "CURRENCY",
                    "CURRENCY_CODE",
                    "INDICATOR_ID",
                    "REPORT_PERIOD",
                    "RATE_ITEM",
                )
            ] == ["001", "Shibor人民币", "CNY", i, period, item]
            assert r["IR_RATE"] * 10000 == rates[r["REPORT_DATE"][:10]][col]
            if j:
                assert r["CHANGE_RATE"] == (r["IR_RATE"] - rows[j - 1]["IR_RATE"]) * 100


def calc(rates, cutoff, lag):
    keys = sorted(d for d in rates if d < cutoff)
    if lag:
        keys = keys[:-lag]
    old = keys[-80:-60]
    now = keys[-20:]
    assert len(old) == len(now) == 20

    def twice(days, i):
        return sum(sorted(rates[d][i] for d in days)[9:11])

    return {
        "span": [old[0], old[-1], now[0], now[-1]],
        "twice": [twice(now, i) - twice(old, i) for i in range(3)],
    }


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_rates():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    rates = daily(doc)
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        earlier = paths(stage, g, dates, prices)
        z = doc["publication_proxy"][stage]
        for mode, reported in {"issue": z, **z["alternatives"]}.items():
            moves = {}
            for w in g["windows"]:
                t = w["origin"]
                cutoff = t if mode == "fixed" else w["issued_on"]
                row = calc(rates, cutoff, 5 if mode == "delayed" else 0)
                assert reported["calendar"][t] == row
                for k, v in earlier.get(t, {}).items():
                    f = w["cities"][k]["forecast_pct"]["A"]
                    if abs(f - v["P"]) < 1e-12:
                        continue
                    strong = v["D"] * f < 0
                    a, b, c = [abs(d) > 2 and d * f > 0 for d in row["twice"]]
                    flags = "".join(
                        name
                        for name, ok in zip(
                            "PBCD",
                            [strong and b and c, strong and b, strong and a, b and c],
                            strict=True,
                        )
                        if ok
                    )
                    moves.setdefault(t, {})[k] = {"strong": strong, "actions": flags}
            assert moves == reported["rows"]
            verify_stats(reported, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
