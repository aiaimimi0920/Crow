"""Freeze the dated CNI single-province clean-price series, never backfill launch."""

import json
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from .city_equity_source import COLUMNS

BOOK = "P020261204384492740236.xls"
CATALOG = "https://www.cnindex.com.cn/index_1020/brochures_1593/201912/" + BOOK
BASE = "https://hq.cnindex.com.cn/market/market/getIndexDailyDataWithDataFormat"
FIRST = "2020-06-03"
LAST = "2026-04-30"
FACTS = "docs/analysis/six-month/CITY_RESALE_LOCALBOND_SOURCES_20261216.json"
CONFLICTS = ("2021-09-02", "2023-12-01")
PROVINCES = (
    "浙江",
    "江苏",
    "广东",
    "四川",
    "山东",
    "贵州",
    "河南",
    "河北",
    "湖南",
    "湖北",
    "云南",
    "福建",
    "辽宁",
    "安徽",
    "陕西",
)


def read(root, file, meta, url):
    raw = (root / file).read_bytes()
    info = json.loads((root / meta).read_bytes())
    stamp = datetime.fromisoformat(info["retrieved"])
    if (
        info["url"] != url
        or sha256(raw).hexdigest() != info["sha256"]
        or stamp.utcoffset() is None
        or stamp.date() <= date.fromisoformat(LAST)
    ):
        raise ValueError("unverified CNI input")
    return raw, info


def catalog(raw):
    import xlrd

    book = xlrd.open_workbook(file_contents=raw)
    sheet = book.sheet_by_name("指数代码")
    if [sheet.cell_value(0, i) for i in (0, 1, 2, 17)] != [
        "指数代码",
        "指数简称",
        "指数全称",
        "发布日期",
    ]:
        raise ValueError("unexpected list layout")
    rows = {}
    for i in range(1, sheet.nrows):
        code = sheet.cell_value(i, 0)
        if code not in range(922111, 922126):
            continue
        prov = PROVINCES[int(code) - 922111]
        name = sheet.cell_value(i, 1)
        full = sheet.cell_value(i, 2).replace(" ", "")
        launch = xlrd.xldate_as_datetime(sheet.cell_value(i, 17), book.datemode).date()
        if (
            prov in rows
            or name.replace(" ", "") != prov + "省地债(净价)"
            or full != "深证" + prov + "省地方政府债券指数(净价)"
            or str(launch) != FIRST
        ):
            raise ValueError("unexpected clean index or launch")
        rows[prov] = {"code": str(int(code)), "name": name, "launch": str(launch)}
    if set(rows) != set(PROVINCES):
        raise ValueError("incomplete provincial list")
    return rows


def tick(v):
    if not isinstance(v, Decimal) or not v.is_finite() or v * 10000 != int(v * 10000):
        raise ValueError("invalid index scale")
    return int(v * 10000)


def quotes(raw, code, name, daily):
    doc = json.loads(raw, parse_int=Decimal, parse_float=Decimal)
    data = doc["data"]
    rows = data["data"]
    if (
        doc["code"] != 200
        or doc["total"] != len(rows)
        or data["indexCode"] != code
        or data["indexName"] != name
        or data["item"] != COLUMNS
    ):
        raise ValueError("unexpected index identity")
    values = {}
    issues = {}
    prev = None
    for row in reversed(rows):
        if len(row) != len(COLUMNS):
            raise ValueError("invalid quote row")
        day = row[0]
        stamp = date.fromisoformat(day)
        close = tick(row[5])
        if (
            str(stamp) != day
            or stamp.weekday() > 4
            or not FIRST <= day <= LAST
            or close <= 0
            or (prev and day <= prev)
        ):
            raise ValueError("invalid closing calendar")
        if daily:
            if close != tick(row[1]):
                raise ValueError("different daily price")
            if prev:
                err = close - values[prev] - tick(row[6])
                if abs(err) > 1:
                    issues[day] = err
        values[day] = close
        prev = day
    return values, issues


def build(root):
    raw, meta = read(root, BOOK, BOOK + ".json", CATALOG)
    indexes = catalog(raw)

    def series(code, name, freq):
        key = code + "-" + freq
        url = (
            f"{BASE}?indexCode={code}&startDate={FIRST}&endDate={LAST}&frequency={freq}"
        )
        raw, info = read(root, key + ".json", key + ".meta.json", url)
        values, issues = quotes(raw, code, name, freq == "day")
        return values, issues, info

    days, _, market = series("399317", "国证A指", "day")
    if len(days) != 1433 or min(days) != FIRST or max(days) != LAST:
        raise ValueError("changed trading calendar")
    ends = list({d[:7]: d for d in days}.values())[-16:]
    matrix = {d: [] for d in days}
    for province in PROVINCES:
        r = indexes[province]
        d, issues, r["daily"] = series(r["code"], r["name"], "day")
        m, _, r["monthly"] = series(r["code"], r["name"], "month")
        if (
            d.keys() != days.keys()
            or list(issues) != list(CONFLICTS)
            or m != {k: d[k] for k in ends}
        ):
            raise ValueError("review calendar, changes or monthly prices")
        r["discrepancies"] = issues
        for day, v in d.items():
            matrix[day].append(v)
    return {
        "catalog": meta,
        "market": market,
        "columns": list(PROVINCES),
        "series": indexes,
        "closes_1e4": matrix,
    }


if __name__ == "__main__":
    import sys

    from src.analysis.six_month.__main__ import ROOT

    data = build(Path(sys.argv[1]))
    blob = (
        json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
            '],"20', '],\n"20'
        )
        + "\n"
    )
    with (ROOT / FACTS).open("xb") as out:
        out.write(blob.encode())
    print(sha256(blob.encode()).hexdigest())
