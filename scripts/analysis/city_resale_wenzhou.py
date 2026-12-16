"""Capture the public aggregate Wenzhou trading bulletin, never listing details."""

import argparse
import json
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import safe_output
from src.analysis.six_month.contracts import add_months

URL = "https://www.wzfg.com/realweb/stat/Count1.jsp"
ZONE = timezone(timedelta(hours=8))
CORE = ("鹿城区", "龙湾区", "瓯海区", "洞头区")
REGIONS = (
    *CORE,
    "乐清市",
    "瑞安市",
    "永嘉县",
    "文成县",
    "平阳县",
    "泰顺县",
    "苍南县",
    "龙港市",
    "海经区",
    "湾新区",
)
HEADER = "许可总面积 住宅许可面积 销售总套数 销售总面积 住宅销售套数 住宅销售面积 交易总套数 交易总面积 住宅交易套数 住宅交易面积"


def number(text, area):
    if not text:
        return None
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,4})?" if area else r"[0-9]+", text):
        raise ValueError("invalid bulletin value")
    return int(Decimal(text) * (10000 if area else 1))


def decode(rows):
    if (
        len(rows) != 4 + len(REGIONS)
        or rows[1] != ["", "商品房", "二手房"]
        or rows[2] != HEADER.split()
        or any(len(r) != 11 for r in rows[3:])
        or [r[0] for r in rows[3:]] != [*REGIONS, "合计"]
    ):
        raise ValueError("changed region or column layout")
    values = {r[0]: [number(x, i % 2) for i, x in enumerate(r[3:])] for r in rows[3:]}
    for i, total in enumerate(values["合计"]):
        observed = [values[k][i] for k in REGIONS if values[k][i] is not None]
        if not observed or total is None or sum(observed) != total:
            raise ValueError("district total mismatch")
    for v in values.values():
        for i in (0, 1, 4, 5):
            if v[i] is not None and v[i + 2] is not None and v[i + 2] > v[i]:
                raise ValueError("residential exceeds total")
    if any(values[k][i] is None for k in CORE for i in (6, 7)):
        raise ValueError("missing core residential value")
    return {
        "all": values["合计"][6:],
        "four_districts": [sum(values[k][i] for k in CORE) for i in (6, 7)],
        "resale_by_region": {k: v[4:] for k, v in values.items()},
    }


def parse(html, taken):
    page = BeautifulSoup(html, "html.parser")
    if "以下各表中的数据单位:面积(万平方米),价格(元),套数(套)" not in page.get_text(
        strip=True
    ):
        raise ValueError("unverified bulletin units")
    months = {}
    annual: dict = {}
    for table in page.select("table"):
        if table.find("table"):
            continue
        rows = [
            [c.get_text(strip=True) for c in r.select("td")] for r in table.select("tr")
        ]
        if not rows or len(rows[0]) != 1:
            continue
        title = rows[0][0]
        match = re.fullmatch(r"(\d{4})年(\d{1,2})月份房地产市场交易情况", title)
        if match:
            month = date(int(match[1]), int(match[2]), 1)
            key = str(month)[:7]
            if key in months or add_months(month, 1) > taken:
                raise ValueError("duplicate or unfinished bulletin")
            months[key] = decode(rows)
        elif re.fullmatch(r"\d{4}年度房地产市场交易情况累计", title):
            if annual:
                raise ValueError("ambiguous cumulative bulletin")
            annual = {"year": title[:4], **decode(rows)}
    if len(months) != 3 or not annual:
        raise ValueError("incomplete bulletin")
    last = date.fromisoformat(max(months) + "-01")
    if set(months) != {str(add_months(last, i))[:7] for i in (-2, -1, 0)}:
        raise ValueError("gap in monthly bulletin")
    return {"monthly": months, "cumulative": annual}


def verify(raw):
    data = raw["html"].encode("gbk")
    stamp = datetime.fromisoformat(raw["retrieved"])
    if (
        raw["url"] != URL
        or sha256(data).hexdigest() != raw["sha256"]
        or stamp.utcoffset() != timedelta(hours=8)
        or stamp > datetime.now(ZONE)
    ):
        raise ValueError("invalid bulletin receipt")
    return {
        **{k: raw[k] for k in ("url", "sha256", "retrieved")},
        "published": None,
        "units": ["units", "m2"],
        **parse(raw["html"], stamp.date()),
    }


def acquire():
    r = requests.get(URL, timeout=20, allow_redirects=False)
    if r.status_code != 200:
        raise ValueError(f"bulletin HTTP {r.status_code}")
    return {
        "url": r.url,
        "retrieved": datetime.now(ZONE).isoformat(),
        "sha256": sha256(r.content).hexdigest(),
        "html": r.content.decode("gbk"),
    }


def compare(old, new):
    if datetime.fromisoformat(new["retrieved"]) <= datetime.fromisoformat(
        old["retrieved"]
    ):
        raise ValueError("non-increasing receipt time")
    a, b = old["monthly"], new["monthly"]
    return {
        "added": sorted(b.keys() - a.keys()),
        "overlap": sorted(a.keys() & b.keys()),
        "revised": sorted(k for k in a.keys() & b.keys() if a[k] != b[k]),
        "regressed": max(b) < max(a),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    target = safe_output(args.output)
    evidence = acquire()
    latest = verify(evidence)
    if args.previous:
        prior = args.previous.read_bytes()
        changes = compare(verify(json.loads(prior)), latest)
        evidence.update(changes=changes, previous_sha256=sha256(prior).hexdigest())
        print(changes)
    payload = (
        json.dumps({**evidence, "extracted": latest}, ensure_ascii=False) + "\n"
    ).encode()
    with target.open("xb") as f:
        f.write(payload)
    print(target, sha256(payload).hexdigest())
