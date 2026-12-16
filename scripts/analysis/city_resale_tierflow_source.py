"""Verify public HTML snapshots without reading prices or following PDF links."""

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

from .market_release_2026 import BEIJING

TABLE = ROOT / "docs/analysis/six-month/CITY_RESALE_TIERFLOW_SOURCES_20261215.json"
NBS = "https://www.stats.gov.cn/sj/sjjd/202304/t20230415_1938659.html"
DETAIL = "https://data.eastmoney.com/report/zw_industry.jshtml?infocode="
LIST = "https://reportapi.eastmoney.com/report/list?industryCode=451&pageSize=100"
SPANS = (
    ("2023-07-01", "2023-12-31"),
    ("2024-01-01", "2024-06-30"),
    ("2024-07-01", "2024-12-31"),
    ("2025-01-01", "2025-06-30"),
    ("2025-07-01", "2025-09-30"),
    ("2025-10-01", "2026-04-11"),
)
WEEK = re.compile(r"第(\d+(?:-\d+)?)周周报")
TRIO = "、".join([r"([+-]?\d+\.\d)%"] * 3)
AREA = re.compile(r"(\d+)(?:个城市|城)(?:二手房)?成交面积为?\d+(?:\.\d+)?万平")
GROWTH = re.compile(
    r"一、?二、?三四线城市(?:二手房)?(?:成交(?:面积)?)?环比增速分别为"
    + TRIO
    + "，?同比增速分别为"
    + TRIO
)


def snapshot(cache, key, url):
    raw = (cache / key).read_bytes()
    info = json.loads((cache / (key + ".json")).read_bytes())
    stamp = datetime.fromisoformat(info["retrieved"])
    if (
        info["url"] != url
        or info["sha256"] != sha256(raw).hexdigest()
        or stamp.tzinfo != BEIJING
        or stamp > datetime.now(BEIJING)
    ):
        raise ValueError("source identity or clock mismatch")
    return raw.decode(), info


def tiers(cache):
    html, info = snapshot(cache, NBS.rsplit("/", 1)[-1], NBS)
    text = "".join(BeautifulSoup(html, "html.parser").get_text().split())
    groups = {}
    for i, (name, n) in enumerate(zip("一二三", (4, 31, 35), strict=True), 1):
        (s,) = set(
            re.findall(name + r"线城市指([^等；。]+)等" + str(n) + "个城市", text)
        )
        keys = s.split("、")
        if len(set(keys)) != n or groups.keys() & set(keys):
            raise ValueError("invalid city tiers")
        groups.update(dict.fromkeys(keys, i))
    return {
        **info,
        "by": "2023-04-15",
        "tiers": {k: v for k, v in groups.items() if k not in HOLDOUT_CITIES},
    }


def facts(lines):
    rows = [
        s
        for s in lines
        if (m := AREA.search(s))
        and "二手房成交" in s[: m.end()]
        and "新房" not in s[m.start() :]
    ]
    if len(rows) != 1:
        return {"skip": "no_unique_passage"}
    s = rows[0]
    sizes = AREA.findall(s)
    if len(sizes) != 1 or "一、二、三线城市" in s:
        return {"skip": "scope"}
    columns = GROWTH.findall(s)
    if len(columns) != 1 or s.count("环比增速分别为") != 1:
        return {"skip": "columns"}
    x = [int(Decimal(v) * 10) for v in columns[0]]
    if min(x) < -1000:
        raise ValueError("impossible growth")
    return {"cities": int(sizes[0]), "wow": x[:3], "yoy": x[3:]}


def article(cache, r, week):
    code = r["infoCode"]
    html, source = snapshot(cache, code + ".html", DETAIL + code)
    meta = json.loads(re.search(r"var zwinfo = (\{.*\})\s*;", html)[1])
    day = r["publishDate"][:10]
    if (
        meta["company_code"] != "80000200"
        or meta["notice_date"][:10] != day
        or meta["info_code"] != code
        or meta["notice_title"] != r["title"]
    ):
        raise ValueError(("wrong report", code))
    stamp = re.fullmatch(
        r"https://pdf\.dfcfw\.com/pdf/H3_" + code + r"_1\.pdf\?(\d{13})\.pdf",
        meta["attach_url"],
    )
    if not stamp:
        raise ValueError(("no attachment timestamp", code))
    link = datetime.fromtimestamp(int(stamp[1]) / 1000, BEIJING)
    by = max(
        link.date(),
        date.fromisoformat(day),
        date.fromisoformat(code[2:10]),
        datetime.fromisoformat(meta["eitime"]).date(),
    )
    if str(by) > source["retrieved"][:10]:
        raise ValueError("impossible report date")
    out = {
        **source,
        "id": code,
        "day": day,
        "entered": meta["eitime"],
        "link_ms": int(stamp[1]),
        "by": str(by),
        "week": week,
    }
    if "-" in week:
        return {**out, "skip": "multiweek"}
    visible = [
        "".join(p.get_text().split())
        for p in BeautifulSoup(html, "html.parser").select("p")
    ]
    lines = ["".join(p.split()) for p in meta["notice_content"].splitlines()]
    data = facts(lines)
    if data != facts(visible):
        raise ValueError(("different visible and embedded rates", code))
    return {**out, **data}


def rebuild(cache):
    catalogs = []
    reports = {}
    for start, end in SPANS:
        raw, source = snapshot(
            cache,
            f"{start}_{end}_80000200.cat",
            f"{LIST}&beginTime={start}&endTime={end}&pageNo=1&qType=1&orgCode=80000200",
        )
        data = json.loads(raw)
        if data["hits"] != len(data["data"]) or data["TotalPage"] != 1:
            raise ValueError("incomplete catalog")
        catalogs.append({**source, "hits": data["hits"]})
        for r in data["data"]:
            title = r["title"]
            match = WEEK.search(title)
            if (
                not match
                or "房地产" not in title
                or any(k in title for k in HOLDOUT_CITIES)
            ):
                continue
            c = r["infoCode"]
            if (
                not re.fullmatch(r"AP\d{18}", c)
                or c in reports
                or r["orgCode"] != "80000200"
                or not start <= r["publishDate"][:10] <= end
            ):
                raise ValueError(("wrong catalog row", c))
            reports[c] = article(cache, r, match[1])
    return {
        "mapping": tiers(cache),
        "catalogs": catalogs,
        "reports": sorted(reports.values(), key=lambda r: (r["day"], r["id"])),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--create", action="store_true")
    data = parser.parse_args()
    out = rebuild(data.cache)
    if data.create:
        out["extracted_at"] = datetime.now(BEIJING).isoformat()
        with TABLE.open("xb") as f:
            f.write((json.dumps(out, ensure_ascii=False, indent=2) + "\n").encode())
    old = json.loads(TABLE.read_bytes())
    out["extracted_at"] = old["extracted_at"]
    if old != out:
        raise ValueError("different market data")
    print(
        sha256(TABLE.read_bytes()).hexdigest(),
        Counter(r.get("skip", "ok") for r in out["reports"]),
    )


if __name__ == "__main__":
    main()
