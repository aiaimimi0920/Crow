"""Extract Beijing PBC narrative releases independently of the monthly spreadsheets."""

import csv
import re
from datetime import date, datetime
from hashlib import sha256
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .city_resale_provinceflow_source import ZONE, link_date

BASE = "https://beijing.pbc.gov.cn/beijing/132014/"
SEASONS = {"": 12, "上半年": 6, "前三季度": 9, "前3季度": 9, "一季度": 3}
TITLE = re.compile(
    r"(\d{4})年((?:1-)?\d+月份?|上半年|一季度|前三季度|前3季度)?北京市(?:货币信贷统计数据报告|金融运行情况|货币信贷运行情况)"
)


def period(title):
    match = TITLE.fullmatch(title)
    if not match:
        return None
    part = match[2] or ""
    mm = (
        SEASONS[part]
        if part in SEASONS
        else int(part.removeprefix("1-").rstrip("月份"))
    )
    return date(int(match[1]), mm, 1).isoformat()[:7]


def rate(body, label):
    pattern = (
        r"人民币"
        + label
        + r"贷款余额[0-9]+(?:\.[0-9]+)?万?亿元[，,；;]"
        + r"(?:比年初增加[0-9]+(?:\.[0-9]+)?亿元，)?同比(增长|下降)([0-9]+(?:\.[0-9]+)?)[%％]"
    )
    hits = re.findall(pattern, body)
    if not hits:
        return ""
    ((way, value),) = hits
    return ("-" if way == "下降" else "") + value


def extract(folder, entry, page):
    name = entry.get_text(strip=True)
    url = urljoin(BASE, entry["href"])
    k = url.split("/")[-2]
    if not k.isdigit() or url != BASE + k + "/index.html":
        raise ValueError("unexpected report url")
    listed = date.fromisoformat(
        entry.find_parent("td").select_one(".hui12").get_text(strip=True)
    )
    path = folder / (k + ".html")
    raw = path.read_bytes()
    h = BeautifulSoup(raw.decode(), "html.parser")
    if h.title.get_text(strip=True) != name:
        raise ValueError("different report")
    dated = date.fromisoformat(h.select_one("meta[name=PubDate]")["content"])
    if (
        datetime.fromisoformat(h.select_one("#shijian").get_text(strip=True)).date()
        != dated
    ):
        raise ValueError("different publication dates")
    body = "".join(h.get_text().split())
    rates = [rate(body, key) for key in ("住户", "各项")]
    links = [
        urljoin(url, a["href"])
        for a in h.select("a[href]")
        if re.search(r"\.(docx?|pdf|xlsx?)$", a["href"], re.IGNORECASE)
    ]
    (attachment,) = links or [""]
    state = "ok" if all(rates) else "attachment" if links else "no_pair"
    published = str(max(dated, listed))
    return {
        "month": period(name),
        "title": name,
        "page": page,
        "url": url,
        "listed": str(listed),
        "dated": str(dated),
        "published": published,
        "strict": max(published, link_date(k)),
        "status": state,
        "household": rates[0],
        "total": rates[1],
        "attachment": attachment,
        "sha256": sha256(raw).hexdigest(),
        "taken": datetime.fromtimestamp(path.stat().st_mtime, ZONE).isoformat(),
    }


def write(folder, path):
    rows = []
    for i in range(1, 21):
        f = folder / ("pbcdata.html" if i == 1 else f"page{i}.html")
        h = BeautifulSoup(f.read_bytes().decode(), "html.parser")
        for a in h.select("span.newslist_style a[href],td.art_titsj a[href]"):
            month = period(a.get_text(strip=True))
            if month and "2015-01" <= month <= "2026-03":
                rows.append(extract(folder, a, i))
    if len(rows) != 135 or len({r["month"] for r in rows}) != 135:
        raise ValueError("unexpected inventory")
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda r: r["month"]))
