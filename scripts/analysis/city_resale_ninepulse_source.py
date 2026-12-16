"""Rebuild a nine-city weekly resale series from public, dated summaries."""

import argparse
import json
import re
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import HOLDOUT_CITIES

from .city_resale_tierflow_source import DETAIL, LIST, snapshot
from .market_release_2026 import BEIJING

TABLE = ROOT / "docs/analysis/six-month/CITY_RESALE_NINEPULSE_SOURCES_20261216.json"
ORG = "80000162"
VOLUME = re.compile(
    r"全国9城成交面积为(\d+)万平米，同比(?:增速([+-]?\d+(?:\.\d)?)%|持平)，前值([+-]?\d+(?:\.\d)?)%"
)


def facts(lines):
    body = "".join("".join(p.split()) for p in lines)
    if "全国9城成交面积为" not in body:
        return {"skip": "missing" if not body else "scope"}
    weeks = set(re.findall(r"(20\d\d)年第(\d+)周", body))
    if len(weeks) != 1:
        return {"skip": "ambiguous_week"}
    if "同期受春节影响基数为0" in body:
        return {"skip": "zero_base"}
    if (
        body.count("全国9城成交面积为") != 1
        or "二手房" not in body.split("全国9城成交面积为")[0][-42:]
    ):
        raise ValueError("ambiguous resale series")
    ((year, week),) = weeks
    ((area, rate, previous),) = VOLUME.findall(body)
    rates = [int(Decimal(x or "0") * 10) for x in (rate, previous)]
    if not 1 <= int(week) <= 53 or min(rates) < -1000 or not int(area):
        raise ValueError("invalid turnover")
    return {
        "year": int(year),
        "week": int(week),
        "area": int(area),
        "yoy": rates[0],
        "previous": rates[1],
    }


def article(html, row, info):
    code = row["infoCode"]
    day = row["publishDate"][:10]
    meta = json.loads(re.search(r"var zwinfo = (\{.*\})\s*;", html)[1])
    if (
        meta["company_code"] != ORG
        or meta["info_code"] != code
        or meta["notice_title"] != row["title"]
        or meta["notice_date"][:10] != day
    ):
        raise ValueError("wrong report")
    match = re.fullmatch(
        r"https://pdf\.dfcfw\.com/pdf/H3_" + code + r"_1\.pdf\?(\d{13})\.pdf",
        meta["attach_url"],
    )
    if not match:
        raise ValueError("unknown attachment")
    ms = int(match[1])
    by = max(
        date.fromisoformat(day),
        date.fromisoformat(code[2:10]),
        datetime.fromisoformat(meta["eitime"]).date(),
        datetime.fromtimestamp(ms / 1000, BEIJING).date(),
    )
    data = facts(meta.get("notice_content", "").splitlines())
    visible = facts(
        p.get_text() for p in BeautifulSoup(html, "html.parser").select("p")
    )
    if visible != data and not (
        data == {"skip": "missing"} and visible == {"skip": "scope"}
    ):
        raise ValueError(("different visible weekly evidence", code, data, visible))
    if str(by) > info["retrieved"][:10] or (
        "year" in data and data["year"] != int(day[:4])
    ):
        raise ValueError("unexpected report date")
    return {
        **info,
        **data,
        "id": code,
        "day": day,
        "entered": meta["eitime"],
        "link_ms": ms,
        "by": str(by),
    }


def read(cache, key, url, fetch):
    path = cache / key
    if fetch and not path.exists():
        import requests

        r = requests.get(url, timeout=22)
        r.raise_for_status()
        if r.url != url:
            raise ValueError("different source")
        info = {
            "url": url,
            "sha256": sha256(r.content).hexdigest(),
            "retrieved": datetime.now(BEIJING).isoformat(),
        }
        with path.open("xb") as f:
            f.write(r.content)
        with (cache / (key + ".json")).open("xb") as f:
            f.write(json.dumps(info).encode())
    return snapshot(cache, key, url)


def rebuild(cache, fetch=False):
    catalogs = []
    reports = {}
    weeks = set()
    for year in (2020, 2021):
        url = f"{LIST}&beginTime={year}-01-01&endTime={year}-12-31&pageNo=1&qType=1&orgCode={ORG}"
        raw, info = read(cache, f"{year}.cat", url, fetch)
        catalog = json.loads(raw)
        if catalog["TotalPage"] != 1 or catalog["hits"] != len(catalog["data"]):
            raise ValueError("incomplete directory")
        catalogs.append({**info, "hits": catalog["hits"]})
        for row in catalog["data"]:
            title = row["title"]
            if (
                "房地产" not in title
                or "周报" not in title
                or any(k in title for k in HOLDOUT_CITIES)
            ):
                continue
            code = row["infoCode"]
            if (
                not re.fullmatch(r"AP\d{18}", code)
                or code in reports
                or row["orgCode"] != ORG
                or int(row["publishDate"][:4]) != year
            ):
                raise ValueError("ambiguous directory row")
            text, stamp = read(cache, code + ".html", DETAIL + code, fetch)
            v = reports[code] = article(text, row, stamp)
            if "week" in v:
                key = year, v["week"]
                if key in weeks:
                    raise ValueError("duplicate issue")
                weeks.add(key)
    return {
        "catalogs": catalogs,
        "reports": sorted(reports.values(), key=lambda v: (v["day"], v["id"])),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    out = rebuild(args.cache, args.fetch)
    if args.create:
        with TABLE.open("xb") as f:
            f.write((json.dumps(out, ensure_ascii=False, indent=2) + "\n").encode())
    if out != json.loads(TABLE.read_bytes()):
        raise ValueError("snapshot changed")
    print(
        sha256(TABLE.read_bytes()).hexdigest(),
        Counter(r.get("skip", "ok") for r in out["reports"]),
    )


if __name__ == "__main__":
    main()
