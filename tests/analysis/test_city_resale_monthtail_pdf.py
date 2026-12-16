"""Second PDF engine, independently corroborating every admitted row and column."""

import csv
import os
import re
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, load

SOURCE = "city-resale-monthtail-source-20261216-v1.json"
SOURCE_SHA = "2824e1c53b6881163b88c3930dba4ef660be3d17cd609ba5416e66d06b174611"
CHAIN = "docs/analysis/six-month/CITY_VOLUME_CHAIN_SOURCES_20261213.csv"


@pytest.mark.skipif(
    "CROW_GJ_CACHE" not in os.environ or not (ROOT / SOURCE).exists(),
    reason="requires pinned PDF cache and receipt",
)
def test_independent_mtd_extraction():
    from pypdf import PdfReader

    root = Path(os.environ["CROW_GJ_CACHE"]).resolve()
    doc = load(SOURCE, SOURCE_SHA)

    def read(name):
        return load(name, doc["inputs"][name])

    flow = read("city-resale-turnspan-source-20261214-v1.json")
    wow = read("city-resale-stockdrain-source-20261215-v1.json")["weekly_wow_pct"]
    raw = (ROOT.parents[1] / CHAIN).read_bytes()
    assert sha256(raw).hexdigest() == flow["table_sha256"]
    total = 0
    for r, f in zip(
        csv.DictReader(raw.decode().splitlines()), flow["sources"], strict=True
    ):
        name = r["url"].split("?")[0].split("/")[-1]
        code = name.split("_")[1]
        file = (root / name).resolve()
        assert file.parent == root and code == f["code"]
        pdf = file.read_bytes()
        assert sha256(pdf).hexdigest() == f["sha256"] == r["sha256"]
        start = int(r["table_page"]) - 1
        pages = PdfReader(BytesIO(pdf)).pages
        text = "\n".join(pages[i].extract_text() for i in (start, start + 1))
        body, source = text.split("二手房成交明细", 1)[1].split("来源", 1)
        assert "".join(body.split()).startswith(
            "（万平方米）城市本周成交周环比周同比月累计值月同比年累计值年同比"
        )
        assert r["vendor"] in "".join(source.split())[:20].lower()
        assert doc["reports"][code].keys() == f["cities"].keys()
        for k, values in f["cities"].items():
            pattern = rf"{k}\s+(\d+\.\d)\s+([-+]?\d+)%\s+([-+]?\d+)%\s+(\d+\.\d)\s+([-+]?\d+)%\s+([0-9,]+)\s+([-+]?\d+)%"
            matches = re.findall(pattern, body)
            assert len(matches) == 1, (code, k)
            a, b, c, d, e, g, h = matches[0]
            assert [Decimal(a) * 10, int(c), int(g.replace(",", "")), int(h)] == values
            assert int(b) == wow[code][k]
            assert [Decimal(d) * 10, int(e)] == doc["reports"][code][k]
            total += 1
    assert len(doc["reports"]) == 150 and total == 1284
