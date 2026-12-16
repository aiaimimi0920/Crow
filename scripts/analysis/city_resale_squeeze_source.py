"""Reconstruct the early Soochow weekly and cumulative turnover cross-check."""

import argparse
import json
import re
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from .city_resale_pulse_source import BJ, CITIES, checked, read

WEEK = "二手房本周成交情况"
TOTAL = "二手房累计成交情况"
FIELDS = [
    "week",
    "week_prior_year",
    "week_yoy",
    "previous",
    "year",
    "year_prior",
    "year_yoy",
]


def time_bound(t):
    if not re.fullmatch(r"D:\d{14}(?:\+08'00')?", t):
        raise ValueError("unrecognized PDF clock")
    dt = datetime.strptime(t[2:16], "%Y%m%d%H%M%S").replace(tzinfo=BJ)
    return (dt.date() + timedelta(days=int(len(t) == 16))).isoformat()


def columns(s, n):
    part = s.split("北京", 1)[1].split("全国", 1)[0]
    rows = {}
    for k, data in re.findall(r"(" + "|".join(CITIES) + r")([^一-龥]*)", "北京" + part):
        values = data.split()
        if len(values) != n or k in rows:
            raise ValueError("unexpected area columns")
        if not re.fullmatch(r"-?\d+%", values[2]):
            raise ValueError("invalid year comparison")
        areas = [values[i] for i in ([0, 1, 3] if n == 5 else [0, 1])]
        if not all(re.fullmatch(r"\d+\.\d", v) for v in areas):
            raise ValueError("invalid area")
        row = [int(Decimal(v) * 10) for v in areas]
        row.insert(2, int(values[2][:-1]))
        rows[k] = row
    return rows


def extract(s, issued):
    week = s.split(WEEK)[1]
    if TOTAL not in week:
        return {"status": "no_pair"}
    w, y = week.split(TOTAL)

    def dates(text):
        return [
            datetime.strptime(t, "%Y/%m/%d").replace(tzinfo=BJ).date()
            for t in re.findall(r"\d{4}/\d+/\d+", text.split("）")[0])
        ]

    start, end = dates(w)
    last = dates(y)[-1]
    if (end - start).days != 6 or last != end or end.isoformat() > issued:
        return {"status": "mismatch", "end": str(end), "cumulative_end": str(last)}
    if "同比增速" not in w.split("北京")[0]:
        return {"status": "no_week_yoy"}
    if not all("单位：万平米" in v and "同期" in v for v in (w, y)):
        raise ValueError("unexpected comparison units")
    a, b = columns(w, 5), columns(y, 3)
    if not a.keys() & b.keys():
        raise ValueError("no aligned cities")
    return {
        "status": "candidate",
        "end": str(end),
        "unmatched": sorted(a.keys() ^ b.keys()),
        "rows": {k: v + b[k] for k, v in a.items() if k in b},
    }


def report(root, r):
    import pymupdf

    c = r["infoCode"]
    o = read(root / (c + ".meta"))
    if o["date"] != r["publishDate"][:10] or o["id"] != c:
        raise ValueError("directory mismatch")
    html = checked(root / (c + ".html"), o["html"][1]).decode()
    if set(re.findall("H3_" + c + r"_1\.pdf\?(\d{13})\.pdf", html)) != {
        str(o["stamp"])
    }:
        raise ValueError("unexpected link")
    linked = datetime.fromtimestamp(o["stamp"] / 1000, BJ).date().isoformat()
    cutoff = o["date"][:8] + "12"
    if linked >= cutoff:
        return dict(**o, linked=linked, status="late_link")
    raw = checked(root / (c + ".pdf"), o["pdf"][1])
    with pymupdf.open(stream=raw, filetype="pdf") as doc:
        pages = [" ".join(p.get_text().split()) for p in doc]
        times = [doc.metadata[k] for k in ("creationDate", "modDate")]
    issued = (
        datetime.strptime(
            re.findall(r"\d{4}年\d+月\d+日", pages[0].replace(" ", ""))[-1],
            "%Y年%m月%d日",
        )
        .replace(tzinfo=BJ)
        .date()
        .isoformat()
    )
    coded = datetime.strptime(c[2:10], "%Y%m%d").replace(tzinfo=BJ).date().isoformat()
    visible = max(coded, linked, issued, o["date"], *map(time_bound, times))
    (i,) = [
        i
        for i, s in enumerate(pages)
        if WEEK in s and "北京" in s and "上周成交面积" in s
    ]
    info = extract(pages[i], issued) if visible < cutoff else {"status": "late_pdf"}
    return dict(
        **o,
        linked=linked,
        issued=issued,
        page=i + 1,
        times=times,
        visible=visible,
        **info,
    )


def build(root):
    catalogs = read(root / "swcatalog.json")[:3]
    reports = []
    for year, h in zip(range(2017, 2020), catalogs, strict=True):
        data = json.loads(checked(root / f"sw{year}.json", h["sha"]))
        if len(data["data"]) != data["hits"] or data["hits"] != h["n"]:
            raise ValueError("incomplete directory")
        for r in data["data"]:
            if (
                r["orgCode"] != "80000031"
                or r["industryCode"] != "451"
                or not r["publishDate"].startswith(str(year))
            ):
                raise ValueError("wrong directory")
            if "周报" in r["title"] and int(r["publishDate"][8:10]) <= 11:
                reports.append(report(root, r))
    return {"catalogs": catalogs, "fields": FIELDS, "reports": reports}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("capture", type=Path)
    print(json.dumps(build(parser.parse_args().capture), ensure_ascii=False))
