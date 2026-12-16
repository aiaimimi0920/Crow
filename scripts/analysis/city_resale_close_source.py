"""Verify the second-half monthly edition of BOC resale activity reports."""

import argparse
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from .city_resale_pulse_source import BJ, FIELDS, HEADER, TITLE, checked, facts, read


def extract(raw):
    import pymupdf

    with pymupdf.open(stream=raw, filetype="pdf") as doc:
        pages = [" ".join(p.get_text().split()) for p in doc]
        times = [doc.metadata[k] for k in ("creationDate", "modDate")]
    (i,) = [i for i, s in enumerate(pages) if TITLE in s and HEADER in s]

    def day(s):
        stamp = re.search(r"\d{4}年\d+月\d+日", s.replace(" ", ""))[0]
        return (
            datetime.strptime(stamp, "%Y年%m月%d日")
            .replace(tzinfo=BJ)
            .date()
            .isoformat()
        )

    issued = day(pages[0])
    if day(pages[i]) != issued:
        return {"issued": issued, "page": i + 1, "conflicting_header": day(pages[i])}
    context = pages[i - 1] + pages[i].split(TITLE)[0]
    (month,) = re.findall(r"二手房.{0,42}?；(\d+)月", context.replace(" ", ""))
    created, modified = [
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
        "created": created,
        "modified": modified,
        "rows": facts(pages[i]),
    }


def cutoff(t):
    return str(
        (date.fromisoformat(t).replace(day=1) + timedelta(days=32)).replace(day=12)
    )


def newest(data):
    grouped = {}
    for r in data:
        if "周刊" in r["title"] and int(r["publishDate"][8:10]) >= 12:
            grouped.setdefault(r["publishDate"][:7], []).append(r)
    return [
        max(rs, key=lambda r: (r["publishDate"], r["infoCode"]))
        for rs in grouped.values()
    ]


def report(root, r):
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
    coded = datetime.strptime(c[2:10], "%Y%m%d").replace(tzinfo=BJ).date().isoformat()
    visible = max(coded, linked, o["date"])
    limit = cutoff(o["date"])
    if visible >= limit:
        return dict(**o, linked=linked, status="late_link")
    table = extract(checked(root / (c + ".pdf"), o["pdf"][1]))
    if "conflicting_header" in table:
        return dict(**o, linked=linked, **table, status="date_conflict")
    if not table["created"] or not table["modified"]:
        table.pop("rows")
        return dict(**o, linked=linked, **table, status="missing_clock")
    visible = max(visible, table["issued"], table["created"], table["modified"])
    status = "candidate"
    if visible >= limit:
        status = "late_pdf"
    elif table["month"] != int(o["date"][5:7]) or table["issued"][:7] != o["date"][:7]:
        status = "stale"
    return dict(**o, linked=linked, **table, visible=visible, status=status)


def build(root):
    catalogs = read(root / "catalog.json")
    reports = []
    for year, h in zip(range(2017, 2020), catalogs, strict=True):
        data = json.loads(checked(root / f"boc{year}.json", h["sha"]))
        if len(data["data"]) != data["hits"] or data["hits"] != h["n"]:
            raise ValueError("incomplete directory")
        for r in newest(data["data"]):
            if (
                r["orgCode"] != "80000200"
                or r["industryCode"] != "451"
                or not r["publishDate"].startswith(str(year))
            ):
                raise ValueError("wrong directory")
            reports.append(report(root / "close", r))
    return {"catalogs": catalogs, "fields": FIELDS, "reports": reports}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("capture", type=Path)
    print(json.dumps(build(parser.parse_args().capture), ensure_ascii=False))
