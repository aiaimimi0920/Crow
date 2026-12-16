"""Verify the frozen city cells via a separate parser and exact rational scaling."""

import json
import os
import re
from datetime import date
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

import pytest

from src.analysis.six_month.contracts import HOLDOUT_CITIES
from tests.analysis.test_city_resale_gjshift_replay import ROOT, load

SHEET = (
    Path(__file__).parents[2]
    / "docs/analysis/six-month/CITY_RESALE_POSTFLOW_SOURCES_20261216.json"
)
HASH = "e04ae0ee7d4d2ae0539dccb9568079a8690690f2edf1d80e8f9a3e0551ac7a04"
CACHE = os.environ.get("CROW_SPB_ARCHIVE")
LAST = "city-resale-postflow-20261216-v1.json"
SHA = "e5de0665046a4fefdb651ce893990d8066ef6a0bfa969cec6cea1ec897293d86"


def reports():
    raw = SHEET.read_bytes()
    assert sha256(raw).hexdigest() == HASH
    return json.loads(raw)


def panel_names():
    doc = load(LAST, SHA)
    g = doc["publication_proxy"]["initial"]["groups"]
    names = set(g["joint"] + g["market16"])
    assert len(names) == 68 and names.isdisjoint(HOLDOUT_CITIES)
    return names


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_sealed_city_rows():
    names = panel_names()
    data = reports()["months"]
    assert len(data) == 38 and data["2026-03"]["cities"] == {}
    for m, r in data.items():
        assert r["cities"].keys() <= names
        assert r["ready"] == max([*r["dates"], r["image"] or ""])
        if m <= "2023-09":
            assert r["ready"] == "2023-10-25"
        for c in r["cities"].values():
            assert c.keys() <= (
                {"revenue", "sent"} if m < "2025-07" else {"revenue", "handled"}
            )
            assert all(0 < a < b for a, b in c.values())


def text(node):
    return "".join(node.text_content().split())


def city_cells(d, names):
    cities = {}
    units = {}
    for table in d.xpath("//table"):
        lines = table.xpath(".//tr")
        if "排名城市" not in text(lines[0]):
            continue
        header = text(lines[0])
        label = (
            "revenue"
            if "收入" in header
            else "handled"
            if "处理量" in header
            else "sent"
        )
        unit = re.search("[亿万][件元]", header).group()
        units[label] = unit
        scale = 1000000 if unit.startswith("亿") else 100
        assert len(lines) == 26
        for line in lines[1:]:
            cells = line.xpath(".//td")
            for pos in (1, 4):
                k = text(cells[pos]).removesuffix("市")
                if k not in names:
                    continue
                raw = text(cells[pos + 1])
                n = len(raw.partition(".")[2])
                x = Fraction(raw)
                half = Fraction(1, 2 * 10**n)
                assert label not in cities.setdefault(k, {})
                cities[k][label] = [(x - half) * scale, (x + half) * scale]
    return cities, units


@pytest.mark.skipif(
    not CACHE or not (ROOT / LAST).exists(),
    reason="requires raw SPB archive and receipt",
)
def test_uncached_parser():
    from lxml import html

    folder = Path(CACHE)
    names = panel_names()
    data = reports()
    titles = {}
    for file, h in data["pages"].items():
        raw = (folder / file).read_bytes()
        assert sha256(raw).hexdigest() == h
        for r in json.loads(raw)["data"]["results"]:
            titles[r["title"]] = (
                r["url"].replace("http:", "https:"),
                r["publishedTimeStr"][:10],
            )
    for m, r in data["months"].items():
        url, day = titles[r["title"]]
        assert url == r["url"]
        year, number = map(int, m.split("-"))
        tokens = [
            str(number) + "月",
            f"1-{number}月",
            {3: "一季度", 6: "上半年", 12: ""}.get(number, "-"),
        ]
        assert any(
            str(year) + "年" + v + "邮政行业" in r["title"].replace("月份", "月")
            for v in tokens
        )
        f = folder / url.split("/")[-1]
        raw = f.read_bytes()
        assert sha256(raw).hexdigest() == r["sha256"]
        assert json.loads(f.with_suffix(".json").read_bytes()) == [
            url,
            url,
            r["retrieved"],
            r["sha256"],
        ]
        d = html.fromstring(raw.decode("utf8"))
        dates = [
            day,
            re.search(r"日期：\s*(\d{4}-\d\d-\d\d)", d.text_content()).group(1),
        ]
        for field in ("PubDate", "others"):
            dates.append(
                re.search(
                    r"\d{4}-\d\d-\d\d", d.xpath(f"//meta[@name='{field}']/@content")[0]
                ).group()
            )
        assert dates == r["dates"]
        images = [
            str(date.fromisoformat(v))
            for s in d.xpath("//img/@src")
            for v in re.findall(r"(20\d{6})\d{6,}", s)
        ]
        assert max(images, default=None) == r["image"]
        assert city_cells(d, names) == (r["cities"], r["units"])
