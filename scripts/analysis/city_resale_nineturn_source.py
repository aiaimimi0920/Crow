"""Independent later weekly editions; never bridge breaks in city count."""

import argparse
import json
import re
from collections import Counter
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import HOLDOUT_CITIES

from .city_resale_ninepulse_source import ORG, read
from .city_resale_tierflow_source import DETAIL, LIST
from .market_release_2026 import BEIJING

TABLE = ROOT / "docs/analysis/six-month/CITY_RESALE_NINETURN_SOURCES_20261216.json"
SPANS = [
    (f"{y}-{a}", f"{y}-{b}")
    for y in range(2022, 2026)
    for a, b in (("01-01", "06-30"), ("07-01", "12-31"))
] + [("2026-01-01", "2026-04-15")]
VOLUME = re.compile(
    r"全国(\d+)城二手房成交面积为(\d+)万平米，同比(?:增速([+-]?\d+)%|持平)，前值([+-]?\d+)%"
)


def facts(lines):
    body = "".join("".join(p.split()) for p in lines)
    values = VOLUME.findall(body)
    if not values:
        return {"skip": "no_pair"}
    groups = set(re.findall(r"(\d{4})年第(\d+)周", body))
    if len(groups) != 1 or len(values) != 1 or re.search(r"第\d+[-至、]\d+周", body):
        return {"skip": "ambiguous"}
    year, week = map(int, groups.pop())
    cities, area, rate, prev = values[0]
    yoy, previous = int(rate or 0) * 10, int(prev) * 10
    if (
        not 1 <= week <= 53
        or min(yoy, previous) < -1000
        or not min(int(cities), int(area))
    ):
        raise ValueError("invalid resale figures")
    return {
        "year": year,
        "week": week,
        "cities": int(cities),
        "area": int(area),
        "yoy": yoy,
        "previous": previous,
    }


def article(html, row, stamp):
    code = row["infoCode"]
    day = row["publishDate"][:10]
    meta = json.loads(re.search(r"var zwinfo = (\{.*\})\s*;", html)[1])
    if (
        meta["company_code"] != ORG
        or meta["info_code"] != code
        or meta["notice_title"] != row["title"]
        or meta["notice_date"][:10] != day
    ):
        raise ValueError("wrong weekly publication")
    link = re.fullmatch(
        r"https://pdf\.dfcfw\.com/pdf/H3_" + code + r"_1\.pdf\?(\d{13})\.pdf",
        meta["attach_url"],
    )
    if not link:
        raise ValueError("unknown link clock")
    ms = int(link[1])
    by = max(
        date.fromisoformat(day),
        date.fromisoformat(code[2:10]),
        datetime.fromisoformat(meta["eitime"]).date(),
        datetime.fromtimestamp(ms / 1000, BEIJING).date(),
    )
    v = facts(meta.get("notice_content", "").splitlines())
    if v != facts(p.get_text() for p in BeautifulSoup(html, "html.parser").select("p")):
        raise ValueError(("different visible rates", code))
    if str(by) > stamp["retrieved"][:10]:
        raise ValueError("future source")
    return {
        **stamp,
        **v,
        "id": code,
        "day": day,
        "entered": meta["eitime"],
        "link_ms": ms,
        "by": str(by),
    }


def rebuild(cache, fetch=False):
    catalogs = []
    reports = {}
    weeks = set()
    for start, end in SPANS:
        url = f"{LIST}&beginTime={start}&endTime={end}&pageNo=1&qType=1&orgCode={ORG}"
        raw, info = read(cache, start + ".cat", url, fetch)
        catalog = json.loads(raw)
        if catalog["TotalPage"] != 1 or catalog["hits"] != len(catalog["data"]):
            raise ValueError("partial catalog")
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
                or not start <= row["publishDate"][:10] <= end
            ):
                raise ValueError("ambiguous directory row")
            text, stamp = read(cache, code + ".html", DETAIL + code, fetch)
            v = reports[code] = article(text, row, stamp)
            if "week" in v:
                key = v["year"], v["week"]
                if key in weeks:
                    raise ValueError(("duplicate issue", key))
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
        raise ValueError("different source")
    print(
        sha256(TABLE.read_bytes()).hexdigest(),
        Counter(r.get("cities", "excluded") for r in out["reports"]),
    )


if __name__ == "__main__":
    main()
