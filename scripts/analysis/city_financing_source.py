"""Verify dated BOC rate sheets and the monthly National Interbank Funding Center quotes."""

from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from urllib.request import HTTPRedirectHandler, build_opener

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .market_release_2026 import BEIJING
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_FINANCING_PROTOCOL_20261212.md"
PROTOCOL_SHA = "5dd49a8e9088e2260ddfff4e100acfd337190eeef2d14ca5428d0a5836cbe074"
BASE = "https://www.bankofchina.com/fimarkets/lilv/fd32/"
LPR = "贷款市场报价利率（LPR）"
SHEET = "人民币贷款利率表"
QUOTE_LINK = "./201310/t20131031_2591219.html"
LAST = "2026-11-20"
DATES = (
    "2011-02-09",
    "2011-04-06",
    "2011-07-07",
    "2012-06-08",
    "2012-07-06",
    "2014-11-22",
    "2015-03-01",
    "2015-05-11",
    "2015-06-28",
    "2015-08-26",
    "2015-10-24",
)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def read(name: str, url: str, cache: Path | None) -> bytes:
    limit = 500_000
    if cache is None:
        with build_opener(NoRedirect).open(url, timeout=30) as resp:
            if resp.status != 200 or resp.url != url:
                raise ValueError("unexpected rate sheet response")
            raw = resp.read(limit + 1)
    else:
        path = cache / f"{name}.html"
        if path.resolve().parent != cache.resolve():
            raise ValueError("outside rate cache")
        with path.open("rb") as stream:
            raw = stream.read(limit + 1)
    if not 0 < len(raw) <= limit:
        raise ValueError("invalid rate sheet size")
    return raw


def directory(raw: bytes) -> dict[str, str]:
    soup = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
    links = {}
    for a in soup.select("li a[href]"):
        title = a.get_text(strip=True)
        if title == LPR:
            key, day = "boc", LAST
        elif title.startswith(SHEET) and title[len(SHEET) :] >= DATES[0]:
            key = day = title[len(SHEET) :]
        else:
            continue
        link = str(a["href"])
        if (
            key in links
            or a.get("title") != title
            or not a.parent
            or [
                s.get_text(strip=True).replace(" ", "") for s in a.parent.select("span")
            ]
            != [f"[{day}]"]
            or not re.fullmatch(r"[.]/[0-9]{6}/t[0-9]{8}_[0-9]+[.]html", link)
            or (key == "boc" and link != QUOTE_LINK)
        ):
            raise ValueError("ambiguous rate directory entry")
        links[key] = BASE + link[2:]
    if set(links) != {*DATES, "boc"} or len(set(links.values())) != len(links):
        raise ValueError("changed historical rate directory")
    return links


def points(token: str) -> int:
    if not re.fullmatch(r"[1-9][.][0-9]{2}", token):
        raise ValueError("invalid annual rate format")
    return int(Decimal(token) * 100)


def parse(raw: bytes, key: str) -> list[tuple[str, int]]:
    soup = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
    headers = [x.get_text(strip=True) for x in soup.select("h2")]
    tables = soup.select("table")
    if len(tables) != 1:
        raise ValueError("expected one rate table")
    rows = [
        [x.get_text(strip=True) for x in tr.select("td,th")]
        for tr in tables[0].select("tr")
    ]
    if key != "boc":
        if (
            key not in DATES
            or headers != [SHEET + key]
            or not rows
            or rows[0] != ["项目", "年利率（%)"]
            or rows.count(["二、中长期贷款", ""]) != 1
        ):
            raise ValueError("different benchmark date or scope")
        found = [i for i, r in enumerate(rows) if r[:1] == ["五年以上"]]
        if (
            len(found) != 1
            or found[0] <= rows.index(["二、中长期贷款", ""])
            or len(rows[found[0]]) != 2
        ):
            raise ValueError("ambiguous long term rate")
        return [(key, points(rows[found[0]][1]))]
    if (
        headers != [LPR, "全国银行间同业拆借中心发布的" + LPR]
        or len(rows) != 89
        or rows[0] != ["LPR报价", "1年期", "5年期以上"]
        or rows[1][:1] != [LAST]
    ):
        raise ValueError("unexpected LPR periods or tenor")
    result = []
    for i, (iso, short, long) in enumerate(reversed(rows[1:])):
        day = date.fromisoformat(iso)
        if (
            day.isoformat() != iso
            or day.replace(day=1) != add_months(date(2019, 8, 1), i)
            or day.day < 20
            or not short.endswith("%")
            or not long.endswith("%")
        ):
            raise ValueError("invalid quote day or unit")
        points(short[:-1])
        result.append((iso, points(long[:-1])))
    return result


def collect(cache: Path | None) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    index = BASE + "index.html"
    raw = read("archive", index, cache)
    links = directory(raw)
    hashes = {index: sha256(raw).hexdigest()}
    sources = []
    for key in (*DATES, "boc"):
        url = links[key]
        raw = read(key, url, cache)
        values = parse(raw, key)
        now = datetime.now(BEIJING)
        hashes[url] = sha256(raw).hexdigest()
        for day, bp in values:
            if date.fromisoformat(day) > now.date():
                raise ValueError("future rate sheet")
            sources.append(
                {
                    "series": "lpr" if key == "boc" else "benchmark",
                    "effective_or_quote_day": day,
                    "annual_bp": bp,
                    "source_url": url,
                    "input_available_at": now.isoformat(),
                }
            )
    return {
        "kind": "boc_long_rate_calendar_v1",
        "historical_vintage_verified": False,
        "protocol_sha256": PROTOCOL_SHA,
        "extractor_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "snapshot_sha256": hashes,
        "sources": sources,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    report = collect(args.cache)
    body = json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(body)
    print(path, sha256(body.encode()).hexdigest(), len(report["sources"]))


if __name__ == "__main__":
    main()
