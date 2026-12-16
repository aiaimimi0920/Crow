"""Reproduce the locked first-home borrowing evidence from retained public reports."""

import json
import re
import sys
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.contracts import HOLDOUT_CITIES

NAMES = {"全国", "北京", "武汉", "广州", "深圳", "杭州", "南京", "长沙", "重庆"}


def checked(f, h):
    b = f.read_bytes()
    if sha256(b).hexdigest() != h:
        raise ValueError(f.name)
    return b


def scan(root):
    catalogs = []
    records = {}
    for year in range(2017, 2026):
        files = json.loads((root / f"meta{year}.json").read_bytes())
        count = 0
        seen = set()
        for i, m in enumerate(files, 1):
            if m["file"] != f"{year}-01-01-{i}" or m["count"] != files[0]["count"]:
                raise ValueError("catalog index mismatch")
            f = root / (m["file"] + ".json")
            page = json.loads(checked(f, m["sha"]))
            count += len(page["data"])
            for r in page["data"]:
                title = r["title"]
                seen.add(r["infoCode"])
                if r["orgSName"] != "中银国际" or not all(
                    k in title for k in ("信贷", "月报")
                ):
                    continue
                if any(k in title for k in HOLDOUT_CITIES):
                    continue
                records[r["infoCode"]] = r
        if count != files[0]["count"] or len(seen) != count:
            raise ValueError("missing or duplicate report")
        catalogs.extend(files)
    return catalogs, records


def table(doc):
    sheet = doc[9]
    if "重点城市平均房贷利率统计" not in "".join(sheet.get_text().split()):
        if any(
            "重点城市平均房贷利率统计" in "".join(p.get_text().split()) for p in doc
        ):
            raise ValueError("unexpected page")
        return {}
    words = sheet.get_text("words")
    (country,) = [w for w in words if w[4] == "全国"]
    cols = sorted(w[0] for w in words if abs(w[1] - country[1]) < 2)
    if len(cols) != 6:
        raise ValueError("unknown columns")
    rows = {}
    for w in words:
        name = w[4]
        if (
            name not in NAMES
            or abs(w[0] - country[0]) > 3
            or not 0 <= w[1] - country[1] < 105
        ):
            continue
        row = [None] * 5
        for cell in words:
            if abs(cell[1] - w[1]) >= 2 or cell[0] <= cols[0] + 3:
                continue
            (i,) = [j for j, x in enumerate(cols[1:]) if abs(x - cell[0]) < 15]
            if row[i] is not None:
                raise ValueError("duplicate cell")
            row[i] = cell[4]
        if name in rows or any(row[i] is None for i in (0, 3)):
            raise ValueError("misaligned row")
        rows[name] = row
    return rows


def report(root, code, r):
    import pymupdf
    from pypdf import PdfReader

    meta = json.loads((root / (code + ".meta")).read_bytes())
    if meta["id"] != code or meta["date"] != r["publishDate"][:10]:
        raise ValueError("document mismatch")
    html = checked(root / (code + ".html"), meta["html"][1]).decode()
    token = "H3_" + code + "_1.pdf?" + str(meta["stamp"]) + ".pdf"
    if token not in html:
        raise ValueError("missing original link")
    f = root / (code + ".pdf")
    with pymupdf.open(stream=checked(f, meta["pdf"][1]), filetype="pdf") as doc:

        def clock(k):
            return datetime.strptime(
                doc.metadata[k].replace("'", ""), "D:%Y%m%d%H%M%S%z"
            ).isoformat()

        cover = "".join(doc[0].get_text().split())
        issued = date(*map(int, re.findall(r"(20\d\d)年(\d+)月(\d+)日", cover)[0]))
        rows = table(doc)
        result = {
            **meta,
            "title": r["title"],
            "issued": str(issued),
            "created": clock("creationDate"),
            "modified": clock("modDate"),
            "rows": rows,
        }
        if not rows:
            return result
        month = int(re.findall(r"(\d+)月报", r["title"])[0])
        if f"{month}月全国首套房平均贷款利率" not in cover:
            raise ValueError("wrong report period")
        result["month"] = f"{issued.year - int(month > issued.month)}-{month:02}"
        page = "".join(PdfReader(f).pages[9].extract_text().split())
        for name, values in rows.items():
            if name + "".join(x for x in values if x) not in page:
                raise ValueError(f"unmatched independent reading {code} {name}")
        return result


def extract(root):
    catalogs, records = scan(root)
    return {
        "catalogs": catalogs,
        "reports": [report(root, c, r) for c, r in sorted(records.items())],
    }


if __name__ == "__main__":
    print(json.dumps(extract(Path(sys.argv[1])), ensure_ascii=False, indent=2))
