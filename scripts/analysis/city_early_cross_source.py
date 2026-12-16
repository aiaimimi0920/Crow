"""Verify the 2011–12 public copies and extract only the predeclared extra cities."""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT
from src.analysis.six_month.city_reference import Tables
from src.analysis.six_month.contracts import HOLDOUT_CITIES, TRAIN_CITIES, add_months

from .city_barometer import BASKET
from .city_calibration_panel import Calendar
from .city_path_history import GB, SOURCES, extract
from .run_city_regime import _verified

FROZEN = OUTPUT_ROOT / "city-direction-20261212-v1.json"
FROZEN_SHA = "b91b53c8d4f1e8aeecbcf1ba4c58fa2c094b06b1d60c3c4eba070b7fad1231bd"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_EARLY_CROSS_PROTOCOL_20261213.md"
PROTOCOL_SHA = "0cd3024d5e735fbec65db975cc13ba65add540747d3c5a4f5afeef9aa5cc87e1"
CSV = ROOT / "docs/analysis/six-month/CITY_EARLY_CROSS_SOURCES_20261213.csv"
EXTRA = (
    "天津",
    "沈阳",
    "青岛",
    "济南",
    "广州",
    "深圳",
    "福州",
    "厦门",
    "长沙",
    "石家庄",
    "太原",
    "呼和浩特",
    "唐山",
    "无锡",
    "徐州",
    "扬州",
    "蚌埠",
    "惠州",
    "海口",
    "包头",
    "锦州",
    "吉林",
    "牡丹江",
    "秦皇岛",
    "烟台",
    "济宁",
    "平顶山",
    "安庆",
    "泉州",
    "赣州",
    "岳阳",
)
PEERS = tuple(k for k in BASKET if k not in ("昆明", "贵阳", "桂林"))
KEYS = (*EXTRA, *PEERS)
ENGLISH = dict(
    zip(
        [
            "Tianjin",
            "Shenyang",
            "Qingdao",
            "Jinan",
            "Guangzhou",
            "Shenzhen",
            "Fuzhou",
            "Xiamen",
            "Changsha",
            "Shijiazhuang",
            "Taiyuan",
            "Hohhot",
            "Tangshan",
            "Wuxi",
            "Xuzhou",
            "Yangzhou",
            "Bengbu",
            "Huizhou",
            "Haikou",
            "Baotou",
            "Jinzhou",
            "Jilin",
            "Mudanjiang",
            "Qinhuangdao",
            "Yantai",
            "Jining",
            "Pingdingshan",
            "Anqing",
            "Quanzhou",
            "Ganzhou",
            "Yueyang",
            "Nanjing",
            "Hangzhou",
            "Ningbo",
            "Hefei",
            "Nanning",
            "Harbin",
            "Changchun",
            "Dalian",
            "Dandong",
            "Zhengzhou",
            "Luoyang",
            "Nanchang",
            "Jiujiang",
        ],
        KEYS,
        strict=True,
    )
)
if len(set(KEYS)) != 44 or set(KEYS).intersection((*HOLDOUT_CITIES, *TRAIN_CITIES)):
    raise ValueError("unexpected early panel")
HEADER = ["month", "public_by_day", "input_available_at", "sha256_1", "sha256_2", *KEYS]


def manifest() -> list[dict]:
    _verified(PROTOCOL, PROTOCOL_SHA)
    return json.loads(_verified(FROZEN, FROZEN_SHA))["sources"][:19]


def metadata(s: dict) -> list[str]:
    digests = [e["sha256"] for e in s["evidence"]]
    return [
        s["observation_month"],
        s["public_by_day"],
        s["input_available_at"],
        digests[0],
        digests[1] if len(digests) > 1 else "",
    ]


def tick(v: str) -> int:
    if not re.fullmatch(r"[1-9]\d{1,2}(?:\.\d0*)?", v):
        raise ValueError("invalid index precision")
    return round(float(v) * 10)


def select(rows: list[list[str]], english: bool) -> list[int]:
    out = {}
    for row in rows:
        if len(row) != 8:
            raise ValueError("wrong table width")
        for j in (0, 4):
            k = ENGLISH.get(row[j]) if english else row[j]
            if k not in KEYS:
                continue
            if k in out:
                raise ValueError("duplicate city")
            out[k] = tick(row[j + 1])
    if set(out) != set(KEYS):
        raise ValueError("incomplete early panel")
    return [out[k] for k in KEYS]


def parse(m: str, i: int, raw: bytes) -> list[int]:
    # Only called after byte verification and the original title/date/base checks.
    url = SOURCES[m][i]
    if m == "2011-08" and not i:
        raw = raw.replace(b"\xef\xbb\xbf<!-- /8962/", b"<!-- /8962/")
    html = raw.decode("gb18030" if url.split("/")[2] in GB else "utf-8-sig")
    if m == "2012-02" and i == 1:
        html = html[: html.rindex("</tr>") + 5] + "</table>"
    en = m in ("2011-11", "2012-01")
    name = "PriceIndicesofSecond-HandResidentialBuildings" if en else "二手住宅价格指数"
    heading = ["Cities" if en else "城市", name] * 2
    labels = (["M/M", "Y/Y", "FixedBase"] if en else ["环比", "同比", "定基"]) * 2
    found = []
    for part in re.findall(r"(?is)<table\b(?:(?!<table\b).)*?</table>", html):
        if not ("Second-Hand" if en else name) in part:
            continue
        page = Tables()
        page.feed(part)
        for _, rows in page.tables:
            if heading not in rows:
                continue
            start = rows.index(heading)
            if rows[start + 1] != labels:
                raise ValueError("wrong index column")
            body = rows[start + 2 :]
            if en:
                body = body[1:-1]
            found.append(select(body, en))
    if not found or any(x != found[0] for x in found):
        raise ValueError("conflicting copy")
    return found[0]


def rebuild(folder: Path) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(HEADER)
    for s in manifest():
        m = s["observation_month"]
        pages = []
        for i, e in enumerate(s["evidence"], 1):
            raw = _verified(folder / f"{m}-{i}.html", e["sha256"])
            meta = {
                "source_url": e["url"],
                "final": e["resolved_url"],
                "retrieved_at": e["retrieved_at"],
            }
            pages.append((meta, raw))
        if extract(m, pages) != s:
            raise ValueError("changed original bulletin")
        copies = [parse(m, i, b) for i, (_, b) in enumerate(pages)]
        if copies[0] != copies[-1]:
            raise ValueError("reprint mismatch")
        writer.writerow([*metadata(s), *copies[0]])
    return buf.getvalue()


def decode(raw: bytes) -> Calendar:
    reader = csv.reader(io.StringIO(raw.decode("utf-8")), strict=True)
    if next(reader, None) != HEADER:
        raise ValueError("wrong early series")
    cal: Calendar = {}
    for i, (row, s) in enumerate(zip(reader, manifest(), strict=True)):
        m = add_months(date(2011, 6, 1), i)
        if (
            row[:5] != metadata(s)
            or row[0] != str(m)[:7]
            or row[2][:10] <= "2013-04-30"
        ):
            raise ValueError("changed month or acquisition clock")
        if not all(re.fullmatch(r"[1-9]\d{2,3}", x) for x in row[5:]):
            raise ValueError("invalid integer index")
        cal[m] = (
            date.fromisoformat(row[1]),
            {k: int(x) / 10 for k, x in zip(KEYS, row[5:], strict=True)},
        )
    return cal


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--copies", type=Path, required=True)
    data = rebuild(parser.parse_args().copies).encode()
    if data != CSV.read_bytes():
        raise ValueError("changed series")
    print(len(decode(data)), sha256(data).hexdigest())
