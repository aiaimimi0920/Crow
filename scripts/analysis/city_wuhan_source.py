"""Verify Wuhan monthly new commodity housing tables, separately from resale labels."""

from __future__ import annotations

import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from urllib.request import HTTPRedirectHandler, build_opener

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.city_reference import Tables
from src.analysis.six_month.contracts import add_months

from .market_release_2026 import BEIJING
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_WUHAN_DEMAND_PROTOCOL_20261212.md"
PROTOCOL_SHA = "4f29d284860528eb43ea3b65d3df95bac855f25131224bf9802834fa8a89f5b2"
BASE = "https://zgj.wuhan.gov.cn/xxgk/xxgkml/sjfb/spzfxysydjcjb/"
TITLE = re.compile(r"(20[0-9]{2})年([1-9]|1[012])月新建商品房成交统计情况")
PATH = re.compile(r"([0-9]{6})/t\1[0-9]{2}_[0-9]+[.]shtml")
PERIOD = tuple(str(add_months(date(2017, 9, 1), i))[:7] for i in range(111))
MISSING = ("2019-12", "2020-01", "2020-02", "2020-03")
PRESENT = tuple(m for m in PERIOD if m not in MISSING)
DISPUTED = ("2023-06", "2023-09")
DISTRICTS = [
    "江岸区",
    "江汉区",
    "硚口区",
    "汉阳区",
    "青山区",
    "武昌区",
    "洪山区",
    "东西湖区",
    "东湖高新区",
    "经济开发区",
    "江夏区",
    "黄陂区",
    "蔡甸区",
    "新洲区",
    "汉南区",
]
AUTHORS = {"武汉市住房保障和房屋管理局", "武汉市住房和城市更新局"}
NOTE = "注：本表统计范围包括网上签约和部分合同备案注销后的综合统计数据"
LIMIT = 2_200_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def read(name: str, cache: Path | None) -> bytes:
    if not PATH.fullmatch(name) and not re.fullmatch(
        r"index(?:_[1-9][0-9]?)?[.]shtml", name
    ):
        raise ValueError("unexpected Wuhan path")
    if cache is None:
        with build_opener(NoRedirect).open(BASE + name, timeout=30) as r:
            if r.status != 200 or r.url != BASE + name:
                raise ValueError("unexpected government response")
            raw = r.read(LIMIT + 1)
    else:
        path = cache / name.split("/")[-1]
        if path.resolve().parent != cache.resolve():
            raise ValueError("outside source cache")
        with path.open("rb") as stream:
            raw = stream.read(LIMIT + 1)
    if not 0 < len(raw) <= LIMIT:
        raise ValueError("invalid bulletin size")
    return raw


def listing(raw: bytes) -> dict[str, tuple[str, str]]:
    soup = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
    entries = {}
    for a in soup.select("li a[title][href]"):
        title = str(a["title"])
        match = TITLE.fullmatch(title)
        if not match:
            continue
        month = f"{match[1]}-{int(match[2]):02d}"
        if month not in PERIOD:
            continue
        link = str(a["href"])
        stamps = a.parent.select("span") if a.parent else []
        if (
            a.get_text(strip=True) != title
            or month in entries
            or not link.startswith(BASE)
            or not PATH.fullmatch(link[len(BASE) :])
            or len(stamps) != 1
        ):
            raise ValueError(f"{month}: ambiguous government listing")
        entries[month] = (link[len(BASE) :], stamps[0].get_text(strip=True))
    return entries


def number(token: str, area: bool) -> int:
    if not re.fullmatch(
        r"[0-9]{1,9}(?:[.][0-9]{1,2})?" if area else r"[0-9]{1,7}", token
    ):
        raise ValueError("invalid transaction count or area")
    return int(Decimal(token) * 100) if area else int(token)


def reconcile(rows: list[list[str]], month: str) -> dict:
    names = DISTRICTS.copy()
    if month >= "2025-05":
        names.insert(10, "长江新区")
    if (
        rows[:2]
        != [
            ["区域", "商品住房", "写字楼", "商业", "其他", "合计"],
            ["成交套数", "成交面积"] * 5,
        ]
        or rows[-2:] != [["面积单位：平方米"], [NOTE]]
        or any(len(r) != 11 for r in rows[2:-2])
        or [r[0] for r in rows[2:-2]] != [*names, "合计"]
    ):
        raise ValueError(f"{month}: changed housing table scope or unit")
    matrix = [[number(v, i % 2 == 1) for i, v in enumerate(r[1:])] for r in rows[2:-2]]
    total = matrix[-1]
    deltas = [sum(col[:-1]) - col[-1] for col in zip(*matrix, strict=True)]
    mismatches = {
        r[0]: [sum(values[j:8:2]) - values[8 + j] for j in (0, 1)]
        for r, values in zip(rows[2:-2], matrix, strict=True)
    }
    bad = {k: v for k, v in mismatches.items() if any(v)}
    valid = not (bad or any(deltas))
    if min(total[:2]) <= 0 or valid == (month in DISPUTED):
        raise ValueError(f"{month}: unexpected change in arithmetic checks")
    return {
        "districts": len(names),
        "units": total[0],
        "area_hundredths_m2": total[1],
        "district_minus_total": deltas,
        "components_minus_row_total": bad,
        "usable": valid,
    }


def extract(raw: bytes, month: str, listed: str, at: datetime) -> dict:
    html = raw.decode("utf-8-sig")
    soup = BeautifulSoup(html, "html.parser")
    titles = [h.get_text(strip=True) for h in soup.select("h2")]
    meta = [str(x.get("content")) for x in soup.select('meta[name="ArticleTitle"]')]
    stamps = [str(x.get("content")) for x in soup.select('meta[name="PubDate"]')]
    byline = [s for node in soup.select(".option") for s in node.stripped_strings]
    if (
        titles != [f"{month[:4]}年{int(month[5:])}月新建商品房成交统计情况"]
        or meta != titles
        or len(byline) != 2
        or byline[1] not in AUTHORS
        or stamps != byline[:1]
    ):
        raise ValueError(f"{month}: different bulletin or byline")
    pub = datetime.strptime(stamps[0], "%Y-%m-%d %H:%M").replace(tzinfo=BEIJING)
    if (
        listed != str(pub.date())
        or listed[:7] <= month
        or at.tzinfo is None
        or pub > at
    ):
        raise ValueError(f"{month}: inconsistent release calendar")
    page = Tables()
    page.feed(html)
    page.close()
    if len(page.tables) != 1:
        raise ValueError(f"{month}: expected one transaction table")
    return {
        "observation_month": month,
        "snapshot_sha256": sha256(raw).hexdigest(),
        "published_at": pub.isoformat(),
        "input_available_at": at.isoformat(),
        **reconcile(page.tables[0][1], month),
    }


def collect(cache: Path | None) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    entries: dict[str, tuple[str, str]] = {}
    digests = {}
    for i in range(18):
        name = f"index_{i}.shtml" if i else "index.shtml"
        raw = read(name, cache)
        digests[BASE + name] = sha256(raw).hexdigest()
        group = listing(raw)
        if group.keys() & entries.keys():
            raise ValueError("duplicate observation across listings")
        entries.update(group)
        if PERIOD[0] in entries:
            break
    if tuple(sorted(entries)) != PRESENT or len(
        {v[0] for v in entries.values()}
    ) != len(entries):
        raise ValueError("Wuhan directory coverage changed")

    def one(month: str) -> dict:
        path, day = entries[month]
        raw = read(path, cache)
        return {
            "source_url": BASE + path,
            **extract(raw, month, day, datetime.now(BEIJING)),
        }

    with ThreadPoolExecutor(max_workers=3) as pool:
        sources = list(pool.map(one, PRESENT))
    return {
        "kind": "wuhan_new_commodity_housing_monthly_v1",
        "scope": NOTE,
        "missing_months": MISSING,
        "historical_vintage_verified": False,
        "protocol_sha256": PROTOCOL_SHA,
        "extractor_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "directory_sha256": digests,
        "sources": sources,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    report = collect(args.cache)
    text = json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(path, sha256(text.encode()).hexdigest(), len(report["sources"]))


if __name__ == "__main__":
    main()
