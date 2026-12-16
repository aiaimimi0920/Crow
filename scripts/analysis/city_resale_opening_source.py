"""Freeze only policy vintages actually present in each pre-issue Git snapshot."""

import argparse
import csv
import json
import re
from datetime import date, datetime, timedelta, timezone
from hashlib import file_digest, sha256
from pathlib import Path

from src.analysis.six_month.contracts import add_months

from .run_city_resale_ridership_source import REGIONS

CODES = {
    "北京": "BJ",
    "天津": "TJ",
    "河北": "HE",
    "山西": "SX",
    "内蒙古": "NM",
    "辽宁": "LN",
    "吉林": "JL",
    "黑龙江": "HL",
    "江苏": "JS",
    "浙江": "ZJ",
    "安徽": "AH",
    "福建": "FJ",
    "江西": "JX",
    "山东": "SD",
    "河南": "HA",
    "湖北": "HB",
    "湖南": "HN",
    "广东": "GD",
    "广西": "GX",
    "海南": "HI",
    "重庆": "CQ",
    "四川": "SC",
    "贵州": "GZ",
    "云南": "YN",
    "陕西": "SN",
    "甘肃": "GS",
    "青海": "QH",
    "宁夏": "NX",
    "新疆": "XJ",
}
BY_CITY = {city: CODES[r] for r, cities in REGIONS.items() for city in cities}
MONTHS = [f"2022-{i:02}" for i in range(1, 13)] + ["2023-01"]
ZONE = timezone(timedelta(hours=8))
RAW = "https://raw.githubusercontent.com/OxCGRT/covid-policy-tracker/"
COLUMNS = (
    "C2{}_Workplace closing",
    "C5{}_Close public transport",
    "C6{}_Stay at home requirements",
)


def period(month):
    t = date.fromisoformat(month + "-01")
    start = add_months(t, -2)
    return [start + timedelta(days=i) for i in range((t - start).days + 7)]


def fields(record):
    text = ""
    for v, limit in zip(record, (3, 2, 3), strict=True):
        if not v:
            text += "-"
        elif re.fullmatch(r"[0-3](?:\.0+)?", v) and int(v[0]) <= limit:
            text += v[0]
        else:
            raise ValueError("unexpected policy value")
    return text


def extract(path, month):
    days = [d.strftime("%Y%m%d") for d in period(month)]
    valid = set(days)
    panel = {"CHN_" + q: {} for q in CODES.values()}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        r = csv.reader(stream, strict=True)
        head = next(r)
        if head[:6] != [
            "CountryName",
            "CountryCode",
            "RegionName",
            "RegionCode",
            "Jurisdiction",
            "Date",
        ]:
            raise ValueError("unexpected policy schema")
        variant = "M" if COLUMNS[0].format("M") in head else ""
        names = [c.format(variant) for c in COLUMNS]
        if any(head.count(c) != 1 for c in names):
            raise ValueError("inconsistent policy indicators")
        cols = [head.index(c) for c in names]
        for row in r:
            if row[3] not in panel or row[4] != "STATE_TOTAL" or row[5] not in valid:
                continue
            dst = panel[row[3]]
            if row[5] in dst or row[:2] != ["China", "CHN"] or len(row) != len(head):
                raise ValueError("duplicate or inconsistent regional record")
            dst[row[5]] = fields(row[i] for i in cols)
    if not all(panel.values()):
        raise ValueError("missing jurisdiction")
    return names, {
        k[4:]: "".join(v.get(d, "---") for d in days) for k, v in panel.items()
    }


def build(cache):
    book = {}
    for month in MONTHS:
        meta = json.loads((cache / (month + ".meta")).read_bytes())
        raw = (cache / (month + ".json")).read_bytes()
        (record,) = json.loads(raw)
        commit = record["sha"]
        stamp = record["commit"]["committer"]["date"]
        path = cache / (month + ".csv")
        with path.open("rb") as f:
            digest = file_digest(f, "sha256").hexdigest()
        if (
            not re.fullmatch("[a-f0-9]{40}", commit)
            or meta["origin"] != month
            or meta["date"] != stamp
            or datetime.fromisoformat(stamp).astimezone(ZONE).date()
            != date.fromisoformat(month + "-11")
            or commit != meta["commit"]
            or sha256(raw).hexdigest() != meta["metadata"]
            or digest != meta["sha256"]
            or meta["path"]
            not in (
                "data/OxCGRT_latest.csv",
                "data/China/OxCGRT_CHN_latest%20LEGACY.csv",
                "data/China/OxCGRT_CHN_latest.csv",
            )
        ):
            raise ValueError("snapshot mismatch: " + month)
        cols, data = extract(path, month)
        book[month] = {
            **meta,
            "url": RAW + commit + "/" + meta["path"],
            "columns": cols,
            "data": data,
        }
    return book


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    payload = json.dumps(build(args.cache), ensure_ascii=False, indent=2) + "\n"
    with args.output.open("x", encoding="utf-8", newline="\n") as out:
        out.write(payload)
    print(sha256(payload.encode()).hexdigest())
