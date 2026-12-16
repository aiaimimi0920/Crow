"""Rebuild the public turnover fact file from a local capture, without accessing prices."""

import argparse
import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

BJ = timezone(timedelta(hours=8))
CITIES = [
    "北京",
    "深圳",
    "青岛",
    "成都",
    "厦门",
    "无锡",
    "扬州",
    "南充",
    "南京",
    "杭州",
    "南昌",
    "南宁",
    "大连",
]
TITLE = "重点城市二手房成交数据"
HEADER = "城市 上周成交量（平米） 环比上周（%） 当月日均成交量（平米） 环比上月（%） 同比当月（%）"
FIELDS = ["weekly_sqm", "wow_tenths", "daily_sqm", "mom_tenths", "yoy_tenths"]


def read(path):
    return json.loads(path.read_bytes())


def checked(path, expected):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"source digest mismatch: {path.name}")
    return raw


def percentage(s):
    if s == "NA":
        return None
    if not re.fullmatch(r"\d{1,3}(?:,\d{3})*\.\d|\(\d+\.\d\)", s):
        raise ValueError(f"invalid percentage: {s}")
    return int(Decimal(s.strip("()").replace(",", "")) * 10) * (
        -1 if s.startswith("(") else 1
    )


def facts(s):
    table = s.split(TITLE)[1].split("资料来源")[0].strip()
    if not table.startswith(HEADER):
        raise ValueError("unexpected turnover columns")
    rows = {}
    for city, values in re.findall(r"(" + "|".join(CITIES) + r")([^一-龥]*)", table):
        w, dw, d, dm, dy = values.split()
        if city in rows or not all(
            re.fullmatch(r"\d{1,3}(?:,\d{3})*", v) for v in (w, d)
        ):
            raise ValueError("invalid or duplicate turnover row")
        rows[city] = [
            int(w.replace(",", "")),
            percentage(dw),
            int(d.replace(",", "")),
            percentage(dm),
            percentage(dy),
        ]
    if not rows:
        raise ValueError("missing target cities")
    return rows


def extract(raw):
    import pymupdf

    with pymupdf.open(stream=raw, filetype="pdf") as doc:
        pages = [" ".join(p.get_text().split()) for p in doc]
        times = [doc.metadata[k] for k in ("creationDate", "modDate")]

    def day(s):
        return (
            datetime.strptime(
                re.search(r"\d{4}年\d+月\d+日", s.replace(" ", ""))[0], "%Y年%m月%d日"
            )
            .replace(tzinfo=BJ)
            .date()
            .isoformat()
        )

    (i,) = [i for i, s in enumerate(pages) if TITLE in s and HEADER in s]
    issued = day(pages[0])
    if not i:
        raise ValueError("missing observation period")
    if day(pages[i]) != issued:
        return {"issued": issued, "page": i + 1, "conflicting_header": day(pages[i])}
    (month,) = re.findall(r"二手房.{0,42}?；(\d+)月", pages[i - 1].replace(" ", ""))
    parsed = [
        datetime.strptime(t, "D:%Y%m%d%H%M%S+08'00'")
        .replace(tzinfo=BJ)
        .date()
        .isoformat()
        if t
        else None
        for t in times
    ]
    return {
        "issued": issued,
        "page": i + 1,
        "month": int(month),
        "created": parsed[0],
        "modified": parsed[1],
        "rows": facts(pages[i]),
    }


def report(root, r):
    c = r["infoCode"]
    o = read(root / (c + ".meta"))
    if o["date"] != r["publishDate"][:10] or o["id"] != c:
        raise ValueError("catalog mismatch")
    html = checked(root / (c + ".html"), o["html"][1]).decode()
    stamps = set(re.findall("H3_" + c + r"_1\.pdf\?(\d{13})\.pdf", html))
    if stamps != {str(o["stamp"])}:
        raise ValueError("ambiguous attachment date")
    linked = datetime.fromtimestamp(o["stamp"] / 1000, BJ).date().isoformat()
    coded = datetime.strptime(c[2:10], "%Y%m%d").replace(tzinfo=BJ).date().isoformat()
    visible = max(coded, linked, o["date"])
    if visible >= o["date"][:8] + "12":
        return dict(**o, linked=linked, status="late_link")
    if "error" in o:
        o["retry_after"] = o.pop("error")
        o["pdf"] = read(root / (c + ".retry"))
    table = extract(checked(root / (c + ".pdf"), o["pdf"][1]))
    if "conflicting_header" in table:
        return dict(**o, linked=linked, **table, status="date_conflict")
    if not table["created"] or not table["modified"]:
        table.pop("rows")
        return dict(**o, linked=linked, **table, status="missing_clock")
    visible = max(visible, table["issued"], table["created"], table["modified"])
    return dict(
        **o,
        linked=linked,
        **table,
        visible=visible,
        status="candidate" if visible < o["date"][:8] + "12" else "late_pdf",
    )


def build(root):
    catalogs = read(root / "catalog.json")
    reports = []
    for year, h in zip(range(2017, 2020), catalogs, strict=True):
        data = json.loads(checked(root / f"boc{year}.json", h["sha"]))
        if len(data["data"]) != data["hits"] or data["hits"] != h["n"]:
            raise ValueError("incomplete directory")
        for r in data["data"]:
            if (
                r["orgCode"] != "80000200"
                or r["industryCode"] != "451"
                or not r["publishDate"].startswith(str(year))
            ):
                raise ValueError("wrong directory")
            if "周刊" in r["title"] and int(r["publishDate"][8:10]) <= 11:
                reports.append(report(root, r))
    return {"catalogs": catalogs, "fields": FIELDS, "reports": reports}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("capture", type=Path)
    print(json.dumps(build(parser.parse_args().capture), ensure_ascii=False))
