"""Read the two loan demand indices from the same PBC bankers' survey."""

import argparse
import csv
import re
from datetime import date
from decimal import Decimal
from hashlib import sha256
from io import StringIO
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT

from .city_resale_mortgagecost_source import SITE, metadata_day, raw, url_day

TABLE = ROOT / "docs/analysis/six-month/CITY_RESALE_BANKPULSE_SOURCES_20261215.csv"
QUARTERS = [
    f"{y}Q{i}" for y in range(2020, 2026) for i in range(1, 5) if (y, i) >= (2020, 3)
]
SPLIT = "99a850c024049f2f6589e383665b0a2d8b9d8e5f1e21ff573a5ac85e85d6126e"


def extract(pages, digest, q):
    if q == "2020Q4":
        # The text layer duplicates glyphs in adjacent columns; verified visually on p. 2.
        if digest != SPLIT:
            raise ValueError("recheck split page")
        return 2, "51.1", "71.6"
    matches = []
    for page, text in enumerate(pages, 1):
        a = re.findall(r"房地产企业贷款需求指数为(\d{2}\.\d)%", text)
        b = re.findall(r"贷款总体需求指数为(\d{2}\.\d)%", text)
        if a or b:
            if len(a) != 1 or len(b) != 1:
                raise ValueError("unpaired demand indices")
            matches.append((page, a[0], b[0]))
    if len(matches) != 1:
        raise ValueError((q, matches))
    return matches[0]


def source(folder, q):
    import pymupdf

    html = q + ".html"
    url = (folder / (html + ".txt")).read_text(encoding="utf8").split(" ", 1)[1]
    if not url.startswith(SITE + "diaochatongjisi/116219/116227/"):
        raise ValueError("unexpected bank survey URL")
    body, taken = raw(folder, html, url)
    h = BeautifulSoup(body, "html.parser")
    title = "".join(h.title.get_text().split())
    if title != q[:4] + "年第" + "一二三四"[int(q[-1]) - 1] + "季度银行家问卷调查报告":
        raise ValueError((q, title))
    (published,) = re.findall(r"20\d\d-\d\d-\d\d", h.get_text(strip=True))
    (pdf,) = {
        urljoin(url, a["href"]).replace("http://www.pbc.gov.cn/", SITE)
        for a in h.select("a[href]")
        if a["href"].lower().endswith(".pdf")
    }
    blob, received = raw(folder, q + ".pdf", pdf)
    digest = sha256(blob).hexdigest()
    with pymupdf.open(stream=blob, filetype="pdf") as doc:
        pages = ["".join(p.get_text().split()) for p in doc]
        page, estate, total = extract(pages, digest, q)
        created, modified = [
            metadata_day(doc.metadata[k]) for k in ("creationDate", "modDate")
        ]
    strict = max(published, url_day(url), url_day(pdf), created, modified)
    return {
        "quarter": q,
        "page": page,
        "estate": estate,
        "total": total,
        "published": published,
        "created": created,
        "modified": modified,
        "strict": strict,
        "retrieved": max(taken, received),
        "detail": url,
        "pdf": pdf,
        "html_sha256": sha256(body).hexdigest(),
        "pdf_sha256": digest,
    }


def parse(data):
    result = {}
    for q, r in zip(QUARTERS, csv.DictReader(StringIO(data.decode())), strict=True):
        m = date(int(q[:4]), 3 * int(q[-1]), 1)
        stamp = max(
            r["published"],
            r["created"],
            r["modified"],
            url_day(r["pdf"]),
            url_day(r["detail"]),
        )
        if (
            r["quarter"] != q
            or not r["created"]
            or stamp != r["strict"]
            or not str(m) <= r["published"] <= stamp <= r["retrieved"][:10]
        ):
            raise ValueError("unmatched survey clock")
        values = [Decimal(r[k]) for k in ("estate", "total")]
        if not all(0 <= v <= 100 and v.as_tuple().exponent == -1 for v in values):
            raise ValueError("invalid survey percentage")
        result[m] = {
            "q": q,
            "by": stamp,
            "taken": r["retrieved"],
            "ticks": [int(v * 10) for v in values],
        }
    return result


def rebuild(folder):
    rows = [source(folder, q) for q in QUARTERS]
    buf = StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    data = buf.getvalue().encode()
    parse(data)
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--copies", type=Path, required=True)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    result = rebuild(args.copies)
    if args.create:
        with TABLE.open("xb") as target:
            target.write(result)
    if result != TABLE.read_bytes():
        raise ValueError("bank survey changed")
    print(len(QUARTERS), sha256(result).hexdigest())
