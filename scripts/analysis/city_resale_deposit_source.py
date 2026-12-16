"""Extract first-page Bank of China fixed-deposit history from preserved HTML."""

import json
import re
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

BASE = "https://www.bankofchina.com/fimarkets/lilv/fd31/"
TITLE = "人民币存款利率表"
FACTS = "docs/analysis/six-month/CITY_RESALE_DEPOSITCURVE_SOURCES_20261216.json"


def page(root, url):
    file = root / url.split("/")[-1]
    raw = file.read_bytes()
    info = json.loads(file.with_suffix(".html.json").read_bytes())
    stamp = datetime.fromisoformat(info["retrieved"])
    if (
        info["url"] != url
        or sha256(raw).hexdigest() != info["sha256"]
        or stamp.utcoffset() is None
    ):
        raise ValueError("unverified deposit page")
    return BeautifulSoup(raw, "html.parser"), info


def index(soup):
    rows = []
    for a in soup.select("li a[href]"):
        title = a.get_text(strip=True)
        if not title.startswith(TITLE):
            continue
        if title != a.get("title") or not re.fullmatch(
            r"\./\d{6}/t\d{8}_\d+\.html", a["href"]
        ):
            raise ValueError("invalid deposit index link")
        posted = date.fromisoformat(
            a.parent.select_one("span").get_text(strip=True).strip("[] ")
        )
        day = date.fromisoformat(title.removeprefix(TITLE))
        link = date.fromisoformat(a["href"][10:18])
        rows.append(
            (title, urljoin(BASE, a["href"]), str(posted), str(max(posted, day, link)))
        )
    return rows


def extract(soup, title):
    if (
        soup.title.get_text(strip=True) != title
        or soup.select_one("h2.title").get_text(strip=True) != title
        or len(soup.select("table")) != 1
    ):
        raise ValueError("wrong deposit page")
    cells = [
        [c.get_text(strip=True) for c in r.select("td, th")]
        for r in soup.select("table tr")
    ]
    if (
        cells[0] not in (["项目", "年利率（%)"], ["项目", "年利率（%）"])
        or cells[1][0] != "一、城乡居民及单位存款"
        or cells[4][0] != "1.整存整取"
        or [c[0].replace("六个月", "半年") for c in cells[5:11]]
        != ["三个月", "半年", "一年", "二年", "三年", "五年"]
        or not cells[11][0].startswith("2.零存整取")
    ):
        raise ValueError("unrecognized deposit terms")
    result = []
    for i in (7, 9, 10):
        if len(cells[i]) != 2 or not re.fullmatch(r"\d{1,2}\.\d{2}", cells[i][1]):
            raise ValueError("invalid quoted rate")
        result.append(int(Decimal(cells[i][1]) * 100))
    return result


def build(root):
    first, a = page(root, BASE + "index.html")
    second, b = page(root, BASE + "index_1.html")
    listing = index(first)
    boundary = index(second)[0]
    if (
        len(listing) != 20
        or len({r[1] for r in listing}) != 20
        or boundary[-1] != "2008-12-23"
        or listing[-1][-1] != "2010-10-20"
        or listing[0][-1] != "2025-05-20"
    ):
        raise ValueError("unreviewed directory change")
    records = []
    for title, url, posted, day in reversed(listing):
        soup, info = page(root, url)
        if (records and day <= records[-1]["public_by"]) or day > info["retrieved"][
            :10
        ]:
            raise ValueError("inconsistent deposit clock")
        records.append(
            dict(
                info,
                table_day=title[len(TITLE) :],
                posted=posted,
                public_by=day,
                bp=extract(soup, title),
            )
        )
    return {
        "terms_years": [1, 3, 5],
        "indexes": [a, b],
        "next_first": boundary[-1],
        "records": records,
    }


if __name__ == "__main__":
    import sys

    from src.analysis.six_month.__main__ import ROOT

    blob = (
        json.dumps(build(Path(sys.argv[1])), ensure_ascii=False, indent=2) + "\n"
    ).encode()
    with (ROOT / FACTS).open("xb") as target:
        target.write(blob)
    print(sha256(blob).hexdigest())
