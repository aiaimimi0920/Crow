"""Verify the original two-column monthly resale area tables, without OCR."""

import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

from src.analysis.six_month.contracts import HOLDOUT_CITIES

from .city_resale_borrow_source import checked

CITIES = {
    "深圳",
    "厦门",
    "北京",
    "杭州",
    "南宁",
    "南京",
    "扬州",
    "青岛",
    "成都",
    "韶关",
    "无锡",
}
HEAD = ["能级", "城市", "成交面积", "环比", "同比"] * 2


def records(root, catalogs):
    selected = {}
    for m in catalogs:
        page = json.loads(checked(root / (m["file"] + ".json"), m["sha"]))
        for r in page["data"]:
            title = r["title"]
            if (
                r["publishDate"][:4] < "2021"
                or not r["orgSName"].startswith("中银")
                or not title.startswith("房地产行业")
                or "月月报" not in title
                or any(k in title for k in HOLDOUT_CITIES)
            ):
                continue
            c = r["infoCode"]
            if not re.fullmatch("AP[0-9]{18}", c) or c in selected:
                raise ValueError("unexpected report id")
            selected[c] = r
    return selected


def table(words, title):
    heads = [w[1] for w in words if w[4] == "能级"]
    if not heads:
        return
    top = min(heads)
    caption = "".join(w[4] for w in sorted(words) if top - 23 < w[1] < top - 2)
    found = re.fullmatch(
        r"(20\d\d)年(\d+)月全国重点城市二手房成交面积（单位：万平）", caption
    )
    if not found:
        return
    year, mon = map(int, found.groups())
    if not re.match(
        r"房地产行业(?:" + str(year) + r"年)?" + str(mon) + r"月月报", title
    ):
        raise ValueError("period mismatch")
    header = sorted(w for w in words if abs(w[1] - top) < 2)
    if [w[4] for w in header] != HEAD:
        raise ValueError("unexpected monthly table header")
    footer = min(
        (w[1], w[4]) for w in words if w[4].startswith("资料来源") and w[1] > top
    )
    vendor = re.match("资料来源：(万得|同花顺)", footer[1])[1]
    rows = {}
    for x, y, _, _, city, *_ in words:
        if city not in CITIES or not top + 2 < y < footer[0]:
            continue
        (start,) = [i for i in [1, 6] if abs(header[i][0] - x) < 6]
        if city in rows:
            raise ValueError("duplicate city")
        row = []
        for col in header[start + 1 : start + 4]:
            vals = [
                w[4]
                for w in words
                if abs(w[1] - y) < 2 and abs((w[0] + w[2] - col[0] - col[2]) / 2) < 13
            ]
            if len(vals) > 1:
                raise ValueError("duplicate value")
            row.append(vals[0] if vals else None)
        rows[city] = row
    if not {"北京", "深圳"} <= rows.keys():
        raise ValueError("unrecognized table")
    return {"month": f"{year}-{mon:02}", "vendor": vendor, "rows": rows}


def report(root, code, r):
    import pymupdf
    from pypdf import PdfReader

    meta = json.loads((root / (code + ".meta")).read_bytes())
    if meta["id"] != code or meta["date"] != r["publishDate"][:10]:
        raise ValueError("document mismatch")
    html = checked(root / (code + ".html"), meta["html"][1]).decode()
    token = "H3_" + code + "_1.pdf?" + str(meta["stamp"]) + ".pdf"
    if token not in html:
        raise ValueError("missing source link")
    f = root / (code + ".pdf")
    with pymupdf.open(stream=checked(f, meta["pdf"][1]), filetype="pdf") as doc:

        def clock(k):
            s = doc.metadata[k]
            if not s and k == "creationDate":
                return None
            return datetime.strptime(s.replace("'", ""), "D:%Y%m%d%H%M%S%z").isoformat()

        cover = "".join(doc[0].get_text().split())
        issued = date(*map(int, re.findall(r"(20\d\d)年(\d+)月(\d+)日", cover)[0]))
        entry = dict(
            **meta,
            title=r["title"],
            issued=str(issued),
            created=clock("creationDate"),
            modified=clock("modDate"),
        )
        matches = []
        for i in range(5, 11):
            if t := table(doc[i].get_text("words"), r["title"]):
                matches.append((i, t))
        if not matches:
            return dict(**entry, status="no_verified_text_table")
        ((i, t),) = matches
        page = "".join(PdfReader(f).pages[i].extract_text().split())
        for city, row in t["rows"].items():
            if city + "".join(v for v in row if v) not in page:
                raise ValueError(f"{code}: parser disagreement for {city}")
        return dict(**entry, status="matched", page=i + 1, **t)


def extract(root):
    path = (
        Path(__file__).resolve().parents[2]
        / "docs/analysis/six-month/CITY_RESALE_BORROW_SOURCES_20261214.json"
    )
    h = "c231946d7458b7f4c58ed5ff5077d91272164c9ed6e071eb87db2edce12e1ad5"
    catalogs = json.loads(checked(path, h))["catalogs"]
    items = records(root, catalogs)
    return {
        "catalog_sha256": h,
        "reports": [report(root, c, r) for c, r in sorted(items.items())],
    }


if __name__ == "__main__":
    print(json.dumps(extract(Path(sys.argv[1])), ensure_ascii=False, indent=2))
