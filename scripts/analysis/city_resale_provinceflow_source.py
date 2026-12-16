"""Audit downloaded PBC monthly tables; only the locked CSV is needed for replay."""

import csv
import re
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256
from urllib.parse import urljoin
from zipfile import ZipFile

from bs4 import BeautifulSoup

ZONE = timezone(timedelta(hours=8))
ROOTS = {
    "湖北": ("https://wuhan.pbc.gov.cn/wuhan/123468/", "hb", "a", "", 39),
    "湖南": ("https://changsha.pbc.gov.cn/changsha/130007/", "hn", "n", "n", 9),
    "浙江": ("https://hangzhou.pbc.gov.cn/hangzhou/125249/", "zj", "z", "z", 11),
}
HEADER = (
    "province",
    "month",
    "scope",
    "page",
    "listed",
    "dated",
    "link_day",
    "metadata_day",
    "available",
    "status",
    "household",
    "total",
    "article_hash",
    "attachment",
    "file_hash",
    "taken",
)


def stamp(value):
    """Keep both the printed date and the Shanghai day; never shift earlier."""
    if value.startswith("D:"):
        raw = value[2:].replace("'", "")
        when = datetime.strptime(raw, "%Y%m%d%H%M%S%z")
    else:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if when.tzinfo is None:
        raise ValueError("missing zone")
    return max(when.date(), when.astimezone(ZONE).date())


def spreadsheet_day(path):
    if path.suffix == ".xlsx":
        with ZipFile(path) as archive:
            xml = archive.read("docProps/core.xml").decode()
        dates = re.findall(r"<dcterms:(?:created|modified)[^>]*>([^<]+)<", xml)
        return max(map(stamp, dates))
    from olefile import OleFileIO

    with OleFileIO(str(path)) as doc:
        meta = doc.get_metadata()
    return max(
        x.replace(tzinfo=timezone.utc).astimezone(ZONE).date()
        for x in (meta.create_time, meta.last_saved_time)
        if x
    )


def scaled(value, province):
    factor = Decimal("0.01") if province == "湖南" else Decimal(100)
    return int((Decimal(str(value)) * factor).to_integral_value(rounding=ROUND_HALF_UP))


def spreadsheet(path, province, title, month):
    from python_calamine import CalamineWorkbook

    with CalamineWorkbook.from_path(str(path)) as book:
        rows = book.get_sheet_by_index(0).to_python()
    header = "".join("".join(str(x).split()) for row in rows[:3] for x in row)
    year, mm = map(int, month.split("-"))
    col = 1
    if province == "浙江":
        # The November 2020 workbook repeats Jan/Feb before a full Jan-Dec run.
        headers = rows[2][1:]
        target = Decimal(year) + Decimal(mm) / 100
        if (
            "浙江省金融机构本外币存贷款数据表" not in header
            or "单位：亿元" not in header
        ):
            return None
        labels = [Decimal(str(x)) for x in headers]
        if (
            labels[-12:] != [Decimal(year) + Decimal(j) / 100 for j in range(1, 13)]
            or labels.count(target) != 1
        ):
            return None
        col = 1 + labels.index(target)
    elif province == "湖南":
        if title.split("月")[-1] not in header or "万元人民币" not in header:
            return None
        if str(rows[1][1]) not in (
            f"{year}.{mm}",
            f"{year}.{mm:02}",
            f"{year}年{mm}月",
        ) and not (isinstance(rows[1][1], date) and str(rows[1][1])[:7] == month):
            return None
    elif title not in header or "单位：亿元" not in header:
        return None
    values = []
    for label in ("住户贷款", "各项贷款"):
        (line,) = [
            row for row in rows if label in str(row[0]) and "注" not in str(row[0])
        ]
        if province == "浙江" and any(line[col + 1 :]):
            return None
        value = line[col]
        if not isinstance(value, (float, int)):
            return None
        values.append(scaled(value, province))
    return values


def pdf(path, title):
    import pymupdf

    with pymupdf.open(path) as doc:
        if doc.page_count != 1:
            raise ValueError("unexpected PDF length")
        meta = doc.metadata
        day = max(stamp(meta[k]) for k in ("creationDate", "modDate") if meta[k])
        text = "".join(doc[0].get_text().split())
    if not text.startswith(title) or "单位：亿元" not in text:
        return day, None
    values = []
    for label in ("住户贷款", "各项贷款"):
        (value,) = re.findall(label + r"([0-9]+\.[0-9]{2})", text)
        values.append(scaled(value, "湖北"))
    return day, values


def link_date(value):
    name = value.split("/")[-1]
    if re.fullmatch(r"[0-9]{19}(?:\.[a-z]+)?", name):
        return date.fromisoformat(f"{name[:4]}-{name[4:6]}-{name[6:8]}").isoformat()
    return ""


def extract(folder, province, k, title, listed, month, direct):
    base, _, prefix, attachment, _ = ROOTS[province]
    page = base + k + "/index.html"
    path = folder / (prefix + k + ".html")
    raw = path.read_bytes()
    html = BeautifulSoup(raw.decode(), "html.parser")
    (dated,) = re.findall(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", html.get_text())
    if title not in html.get_text():
        raise ValueError("report title mismatch")
    links = (
        [direct]
        if direct
        else [
            urljoin(page, a["href"])
            for a in html.select("a[href]")
            if re.search(r"\.(?:xlsx?|pdf)$", a["href"], re.IGNORECASE)
        ]
    )
    (link,) = links or [""]
    day = max(link_date(k), link_date(link))
    status = "no_link"
    scope = "CNY" if "人民币" in title else "all"
    saved = path.stat().st_mtime
    fields = {}
    if not link and province == "湖北" and "单位：亿元" in html.get_text():
        for label, key in (("各项贷款", "total"), ("住户贷款", "household")):
            (amount,) = re.findall(
                label + r"\s+([0-9]+\.[0-9]{1,2})(?=\s)",
                " ".join(html.stripped_strings),
            )
            fields[key] = scaled(amount, province)
        status = "ok"
    if link:
        f = folder / (attachment + k + "." + link.rsplit(".", 1)[1].lower())
        if not f.is_file():
            if k not in ("2924479", "2924484"):
                raise ValueError("missing local attachment")
            status = "http_404"
        else:
            if f.suffix == ".pdf":
                meta, values = pdf(f, title)
            else:
                meta = spreadsheet_day(f)
                values = spreadsheet(f, province, title, month)
            fields.update(
                file_hash=sha256(f.read_bytes()).hexdigest(), metadata_day=str(meta)
            )
            saved = max(saved, f.stat().st_mtime)
            status = "unverified_table"
            if values:
                loan, total = values
                if not 0 < loan < total:
                    raise ValueError("invalid loan balances")
                fields.update(household=loan, total=total)
                status = "ok"
    return {
        "province": province,
        "month": month,
        "scope": scope,
        "page": page,
        "listed": listed,
        "dated": dated,
        "link_day": day,
        "available": max(dated, listed, day, fields.get("metadata_day", "")),
        "status": status,
        "article_hash": sha256(raw).hexdigest(),
        "attachment": link,
        "taken": datetime.fromtimestamp(saved, ZONE).isoformat(),
        **fields,
    }


def inventory(folder):
    data = []
    for province, (base, tag, _, _, last) in ROOTS.items():
        for i in range(1, last + 1):
            filename = tag + ("data" if i == 1 else str(i)) + ".html"
            s = BeautifulSoup((folder / filename).read_bytes().decode(), "html.parser")
            for a in s.select("td.art_titsj a, span.newslist_style a"):
                title = a.get_text(strip=True)
                match = re.fullmatch(
                    r"(\d{4})年(?:(\d{1,2})月)?"
                    + province
                    + r"省金融机构(人民币|本外币)存贷款(?:余额|数据)表",
                    title,
                )
                if not match or (province == "湖北" and match[3] != "人民币"):
                    continue
                month = f"{match[1]}-{int(match[2] or 12):02d}"
                if not "2015-01" <= month <= "2026-03":
                    continue
                k = a["href"].split("/")[-2]
                url = urljoin(base, a["href"])
                direct = (
                    url
                    if re.fullmatch(
                        r"https://wuhan\.pbc\.gov\.cn/wuhan/articleFileDir/2015-\d\d/\d\d/\d+/\d{19}\.xls",
                        url,
                    )
                    else ""
                )
                if not k.isdigit() or not direct and url != base + k + "/index.html":
                    raise ValueError("unexpected article address")
                listed = a.find_parent("td").get_text(strip=True)[-10:]
                date.fromisoformat(listed)
                data.append(extract(folder, province, k, title, listed, month, direct))
    if len(data) != 405 or len({(r["province"], r["month"]) for r in data}) != 405:
        raise ValueError("monthly catalog changed")
    return sorted(data, key=lambda r: (r["province"], r["month"]))


def write(folder, path):
    records = inventory(folder)
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=HEADER, lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
