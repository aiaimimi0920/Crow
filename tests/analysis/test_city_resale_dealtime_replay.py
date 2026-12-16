"""Independent reconstruction of signals, changed calls, coverage and loss."""

import pytest

from tests.analysis.test_city_resale_gjshift_replay import ROOT, ix, load
from tests.analysis.test_city_resale_sellpair_replay import LAST as PARENT
from tests.analysis.test_city_resale_sellpair_replay import SHA as PARENT_SHA

LAST = "city-resale-dealtime-20261216-v1.json"
SHA = "31b9a6a830b0ddbf91df0b552a9f5cfce8d43edb05c666f39e47c2273d2de4f6"

import csv
import os
from datetime import date
from hashlib import sha256
from pathlib import Path

from tests.analysis.test_city_resale_sellpair_replay import verify

FILE = "docs/analysis/six-month/CITY_RESALE_DEALTIME_SOURCES_20261216.csv"


def copies(doc):
    raw = (ROOT.parents[1] / FILE).read_bytes()
    assert sha256(raw).hexdigest() == doc["sources"][FILE]
    return list(csv.DictReader(raw.decode().splitlines()))


@pytest.mark.skipif(not os.getenv("CROW_DEALTIME_CACHE"), reason="needs local articles")
def test_second_article_reader():
    from lxml.html import fromstring

    cache = Path(os.environ["CROW_DEALTIME_CACHE"])
    doc = load(LAST, SHA)
    for r in copies(doc):
        raw = (cache / r["url"].split("/")[-1]).read_bytes()
        assert sha256(raw).hexdigest() == r["sha256"]
        tree = fromstring(
            raw.decode(
                "utf8" if b"utf-8" in raw[:500].lower() else "gb18030", errors="replace"
            )
        )
        (body,) = tree.xpath('//*[@class="left_zw"]')
        assert r["anchor"] in "".join(body.text_content().split())
        stamp = date.fromisoformat(r["published"]).strftime("%Y年%m月%d日")
        assert stamp in tree.text_content()


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_duration_from_text():
    doc = load(LAST, SHA)
    calendar = load(
        "city-resale-dissentrank-20261216-v1.json",
        doc["inputs"]["city-resale-dissentrank-20261216-v1.json"],
    )
    dates = [w["origin"] for w in calendar["publication_proxy"]["initial"]["windows"]]
    result = {}
    for r in copies(doc):
        t = min(q for q in dates if q > r["published"])
        assert t not in result
        s = r["anchor"]
        direction = -1 if "延长" in s else 1
        if direction == 1:
            assert any(q in s for q in ("缩短", "下降", "微降"))
        b = direction if any(q in s for q in ("客", "购房者")) else 0
        v = direction if any(q in s for q in ("业主", "房源", "买卖双方")) else 0
        assert [b, v] == [int(r["buyer"]), int(r["seller"])]
        primary = direction if "环比" in s and ix(t) - ix(r["month"]) == 1 else 0
        result[t] = [primary if b == v else 0, primary, b, v]
    verify(doc, result, PARENT, PARENT_SHA)
