"""Rebuild the quarterly PBC rate register from archived HTML and PDF bytes."""

import argparse
import csv
import re
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from io import StringIO
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT

CSV = ROOT / "docs/analysis/six-month/CITY_RESALE_MORTGAGECOST_SOURCES_20261215.csv"
SITE = "https://www.pbc.gov.cn/"
INDEX = SITE + "zhengcehuobisi/125207/125227/125957/index.html"
TZ = timezone(timedelta(hours=8))
QUARTERS = [f"{y}Q{i}" for y in range(2010, 2026) for i in range(1, 5)]


def metadata_day(stamp):
    if not stamp:
        return ""
    zone = stamp[16:].replace("'", "") or "+0800"
    point = datetime.strptime(stamp[2:16] + zone, "%Y%m%d%H%M%S%z").astimezone(TZ)
    return point.date().isoformat()


def url_day(url):
    dates = re.findall(r"(?<![0-9a-zA-Z])(20\d{6})(?:\d{6,})?(?=[./])", url)
    return max((date.fromisoformat(x).isoformat() for x in dates), default="")


def extract(doc, quarter):
    month = int(quarter[-1]) * 3
    pattern = (
        rf"个人住房贷款(?:利率[^。；]{{1,22}}，{month}月份?)?加权平均利率为?(\d\.\d\d)"
    )
    matches: list[tuple[int, str]] = []
    for i in range(1, 18):
        text = "".join(doc[i - 1].get_text().split())
        if quarter == "2012Q3" and i == 11:
            tail = "".join(doc[i].get_text().split())
            if not text.endswith("9月加权平均利率为") or not re.match(
                r"7\d\.\d\d%", tail
            ):
                raise ValueError("unexpected page break")
            text += tail[1:]
        matches.extend((i, x) for x in re.findall(pattern, text))
    if len({v for _, v in matches}) != 1:
        raise ValueError((quarter, matches))
    page, value = matches[0]
    return ("11-12" if quarter == "2012Q3" else str(page)), value


def raw(folder, key, url):
    stamp, address = (folder / (key + ".txt")).read_text(encoding="utf8").split(" ", 1)
    at = datetime.fromisoformat(stamp)
    if (
        address != url
        or not url.startswith(SITE)
        or at.utcoffset() != timedelta(hours=8)
    ):
        raise ValueError("archive metadata mismatch")
    return (folder / key).read_bytes(), stamp


def detail(folder, q, url):
    import pymupdf

    body, taken = raw(folder, q + ".html", url)
    html = BeautifulSoup(body, "html.parser")
    (published,) = re.findall(r"\d{4}-\d\d-\d\d", html.get_text(strip=True))
    (pdf,) = {
        urljoin(url, a["href"]).replace("http://www.pbc.gov.cn/", SITE)
        for a in html.select("a[href]")
        if a["href"].lower().endswith(".pdf")
    }
    row = {
        "quarter": q,
        "published": published,
        "detail": url,
        "pdf": pdf,
        "html_sha256": sha256(body).hexdigest(),
    }
    if q == "2010Q2" and not (folder / (q + ".pdf")).exists():
        return dict(
            row,
            page="",
            rate_pct="",
            created="",
            modified="",
            strict="",
            relaxed="",
            pdf_sha256="",
            retrieved=taken,
        )
    data, at = raw(folder, q + ".pdf", pdf)
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        page, rate = extract(doc, q)
        created, modified = [
            metadata_day(doc.metadata[k]) for k in ("creationDate", "modDate")
        ]
    relaxed = max(created, modified, published)
    strict = max(relaxed, url_day(url), url_day(pdf))
    if not created or strict > at[:10]:
        raise ValueError("invalid PDF clock")
    return dict(
        row,
        page=page,
        rate_pct=rate,
        created=created,
        modified=modified,
        strict=strict,
        relaxed=relaxed,
        pdf_sha256=sha256(data).hexdigest(),
        retrieved=max(at, taken),
    )


def rebuild(folder):
    data, _ = raw(folder, "list.html", INDEX)
    links: dict[str, str] = {}
    for a in BeautifulSoup(data, "html.parser").select("a[href]"):
        tag = re.match(
            r"(20\d\d)年?第?([一二三四1234])季度", "".join(a.get_text().split())
        )
        if tag:
            q = tag[1] + "Q" + str("一二三四1234".index(tag[2]) % 4 + 1)
            url = urljoin(INDEX, a["href"])
            if links.setdefault(q, url) != url:
                raise ValueError("conflicting reports")
    rows = [detail(folder, q, links[q]) for q in QUARTERS]
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--copies", type=Path, required=True)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    result = rebuild(args.copies)
    if args.create:
        with CSV.open("xb") as target:
            target.write(result)
    if result != CSV.read_bytes():
        raise ValueError("changed quarterly extraction")
    print(len(QUARTERS), sha256(result).hexdigest())
