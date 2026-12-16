"""Verify the separate Wuhan monthly housing briefs, retaining original precision."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT, safe_output

from .city_wuhan_source import AUTHORS, BASE, PATH, PRESENT, read
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_wuhan_demand import SALES, SALES_SHA

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_WUHAN_SUPPLY_PROTOCOL_20261213.md"
PROTOCOL_SHA = "f28d9540fbbb22169a1103b15643ef5d740f2b0c5ab4392e6e66115380bb81c0"
MONTHS = tuple(m for m in PRESENT if m <= "2023-06")
SUFFIX = "武汉市新建住房销（预）售月度监测简报"
TITLE = re.compile(r"(20[0-9]{2})年([1-9]|1[012])月" + SUFFIX)
AREA = r"([1-9][0-9]{0,3}(?:[.][0-9]{1,2})?)万平方米"
FLOW = re.compile(
    r"(?:其中，?|[；。])(新建(?:商品)?住房(?:批准预售|上市(?:供应)?|(?:网签)?销售)面积"
    r"(?:（含预签约）)?)为?" + AREA + r"(?=[，、（。；])"
)
STOCK = re.compile(
    r"截至([0-9]{4}年[0-9]{1,2}月)末，已批准预售尚未网签的商品住房([1-9][0-9]{0,6})套，面积"
    + AREA
    + "。"
)


def directory(hashes: dict, cache: Path) -> dict[str, tuple[str, str]]:
    entries: dict[str, tuple[str, str]] = {}
    for url, digest in hashes.items():
        raw = read(url.removeprefix(BASE), cache)
        if sha256(raw).hexdigest() != digest:
            raise ValueError("changed Wuhan directory")
        page = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
        for a in page.select("li a[title][href]"):
            title = str(a["title"])
            match = TITLE.fullmatch(title)
            if not match:
                continue
            month = f"{match[1]}-{int(match[2]):02d}"
            path = str(a["href"]).removeprefix(BASE)
            dates = a.parent.select("span") if a.parent else []
            if (
                a.get_text(strip=True) != title
                or str(a["href"]) != BASE + path
                or not PATH.fullmatch(path)
                or len(dates) != 1
                or month in entries
            ):
                raise ValueError(f"{month}: ambiguous brief listing")
            entries[month] = path, dates[0].get_text(strip=True)
    if tuple(sorted(entries)) != MONTHS or len({p for p, _ in entries.values()}) != len(
        MONTHS
    ):
        raise ValueError("unexpected brief coverage")
    return entries


def fields(text: str, month: str) -> dict:
    if re.search(r"累计|[0-9][-至—][0-9]+月", text):
        raise ValueError("unexpected cumulative reporting")
    values: dict = {"supply": None, "sales": None, "stock": None}
    for name, area in FLOW.findall(text):
        key = "sales" if "销售" in name else "supply"
        if values[key] is not None or (key == "supply" and "预签约" in name):
            raise ValueError("ambiguous residential flow")
        values[key] = {"name": name, "area_10k_m2": area}
    stocks = STOCK.findall(text)
    if (
        values["sales"] is None
        or (values["supply"] is None) != (month < "2017-12")
        or len(stocks) != int(month >= "2023-01")
    ):
        raise ValueError(f"{month}: changed monthly fields")
    if stocks:
        label, units, area = stocks[0]
        if label != f"{month[:4]}年{int(month[5:])}月":
            raise ValueError("different stock date")
        values["stock"] = {"units": int(units), "area_10k_m2": area}
    return values


def extract(raw: bytes, month: str, listed: str) -> dict:
    page = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
    title = f"{month[:4]}年{int(month[5:])}月{SUFFIX}"
    by = [s for node in page.select(".option") for s in node.stripped_strings]
    bodies = page.select(".article-box")
    if (
        [h.get_text(strip=True) for h in page.select("h2")] != [title]
        or [a.get("content") for a in page.select('meta[name="ArticleTitle"]')]
        != [title]
        or len(by) != 2
        or by[1] not in AUTHORS
        or [a.get("content") for a in page.select('meta[name="PubDate"]')] != by[:1]
        or len(bodies) != 1
    ):
        raise ValueError(f"{month}: inconsistent brief metadata")
    pub = datetime.strptime(by[0], "%Y-%m-%d %H:%M").replace(tzinfo=BEIJING)
    if listed != str(pub.date()) or listed[:7] <= month:
        raise ValueError(f"{month}: inconsistent brief date")
    return {
        "observation_month": month,
        "snapshot_sha256": sha256(raw).hexdigest(),
        "published_at": pub.isoformat(),
        "author": by[1],
        **fields(re.sub(r"\s+", "", bodies[0].get_text()), month),
    }


def collect(index_cache: Path, cache: Path) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    hashes = json.loads(_verified(SALES, SALES_SHA))["directory_sha256"]
    entries = directory(hashes, index_cache)
    rows = []
    for m in MONTHS:
        path, day = entries[m]
        rows.append({"source_url": BASE + path, **extract(read(path, cache), m, day)})
    now = datetime.now(BEIJING)
    if any(datetime.fromisoformat(r["published_at"]) > now for r in rows):
        raise ValueError("future release")
    return {
        "kind": "wuhan_residential_briefs_v1",
        "historical_vintage_verified": False,
        "directory_sha256": hashes,
        "protocol_sha256": PROTOCOL_SHA,
        "extractor_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "sources": [{**r, "input_available_at": now.isoformat()} for r in rows],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--index-cache", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    data = collect(args.index_cache, args.cache)
    raw = (
        json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest(), len(data["sources"]))


if __name__ == "__main__":
    main()
