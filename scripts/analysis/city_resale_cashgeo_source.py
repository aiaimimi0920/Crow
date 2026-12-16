"""Bind three additional RMB balance sheets to their dated public copies."""

import argparse
import csv
import io
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT

from .city_resale_firmflow_source import LOANS
from .city_resale_provinceflow_source import ZONE, link_date, scaled, spreadsheet_day

OUTPUT = "docs/analysis/six-month/CITY_RESALE_CASHGEO_SOURCES_20261215.csv"
REGIONS = {
    "江苏": ("nanjing", "117532", 8),
    "福建": ("fuzhou", "126786", 15),
    "河北": ("shijiazhuang", "131438", 14),
}
KEYS = ("a", "d", "e", "total", "household", "f")
FIELDS = (
    "province",
    "month",
    "page",
    "listed",
    "dated",
    "link_day",
    "metadata_day",
    "available",
    "status",
    "label",
    *KEYS,
    "directory_hash",
    "article_hash",
    "attachment",
    "file_hash",
    "taken",
)


def tidy(x):
    return "".join(str(x).split())


def observation(p, title):
    if p == "福建":
        if title == "福建省金融机构存贷款主要项目表2019112":
            # Attachment caption and workbook must independently identify December.
            return "2019-12"
        match = re.fullmatch(r"福建省金融机构存贷款主要项目表(\d{4})(\d{2})", title)
    elif p == "江苏":
        match = re.fullmatch(r"(\d{4})年(\d{1,2})月江苏省?金融机构信贷收支表", title)
    else:
        match = re.fullmatch(
            r"(\d{4})年(\d{1,2})月[份年]?河北省金融(?:统计数据|机构[（(]含外资[）)]\s*(?:人民币)?存贷款表)",
            title,
        )
    return date(int(match[1]), int(match[2]), 1).isoformat()[:7] if match else None


def columns(p, month, sheet):
    y, m = map(int, month.split("-"))
    if p == "福建":
        if (
            tidy(sheet[0][0]) != "福建省金融机构人民币存贷款主要项目表"
            or tidy(sheet[2][1]) != "余额"
        ):
            return None
        val = sheet[1][0]
        if isinstance(val, (int, float)):
            val = date(1899, 12, 30) + timedelta(days=val)
        if str(val)[:7] != month:
            return None
        return 2, 1
    if p == "河北" and not tidy(sheet[0][0]).startswith(str(y) + "年河北省金融机构"):
        return None
    headers = []
    for i, r in enumerate(sheet):
        if len(r) <= m:
            continue
        if p == "江苏":
            if tidy(r[0]) != "项目" or not str(r[1]).startswith(str(y) + "."):
                continue
            if all(
                str(v) == f"{y}.{j:02}"
                or type(v) in (float, int)
                and Decimal(str(v)) == Decimal(y) + Decimal(j) / 100
                for j, v in enumerate(r[1 : m + 1], 1)
            ):
                headers.append(i)
        elif all(tidy(v) == f"{y}.{j}" for j, v in enumerate(r[1 : m + 1], 1)):
            headers.append(i)
    if len(headers) != 1:
        return None
    return headers[0], m


def parse(p, month, rows):
    lookup = columns(p, month, rows)
    if not lookup:
        return {"status": "calendar"}
    head, col = lookup
    if not any(
        tidy(x) == "单位：亿元" for r in rows[max(0, head - 2) : head] for x in r
    ):
        return {"status": "units"}
    selected = {}
    for row in rows[head + 1 :]:
        label = re.sub(r"^(?:[一二]、|[12]\.|[⒈⒉])", "", tidy(row[0]))
        if label not in (
            "各项存款",
            "住户存款",
            "非金融企业存款",
            "各项贷款",
            "住户贷款",
            *LOANS,
        ):
            continue
        if (
            label in selected
            or type(row[col]) not in (int, float)
            or any(x not in ("", None) for x in row[col + 1 :])
        ):
            return {"status": "ambiguous"}
        selected[label] = scaled(row[col], p)
    names = [k for k in LOANS if k in selected]
    if len(selected) != 6 or len(names) != 1:
        return {"status": "labels"}
    fields = dict(
        zip(
            KEYS,
            [
                selected[k]
                for k in (
                    "各项存款",
                    "住户存款",
                    "非金融企业存款",
                    "各项贷款",
                    "住户贷款",
                    names[0],
                )
            ],
            strict=True,
        )
    )
    a, d, e, total, h, f = fields.values()
    valid = min(fields.values()) > 5 and d + e <= a + 15 and h + f <= total + 15
    return {"status": "ok" if valid else "excess", "label": names[0], **fields}


def table(path, p, m):
    from python_calamine import CalamineWorkbook

    with CalamineWorkbook.from_path(str(path)) as wb:
        names = [
            n for n in wb.sheet_names if "人民币" in n and (p != "江苏" or "江苏" in n)
        ]
        if len(names) != 1:
            return {"status": "currency"}
        rows = wb.get_sheet_by_name(names[0]).to_python()
    return parse(p, m, rows)


def article(folder, start, host, ref, title, k, p, m):
    url = urljoin(start, ref)
    if not url.startswith(start):
        if (
            not re.fullmatch(
                r"/nanjing/articleFileDir/\d{4}-\d\d/\d\d/\d+/[^/]+\.xls", ref
            )
            or host != "nanjing"
        ):
            raise ValueError("unexpected direct attachment")
        return "", "", url, 0
    if url != start + k + "/index.html":
        raise ValueError("unexpected article")
    path = folder / (host + "_" + k + ".html")
    raw = path.read_bytes()
    s = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
    if s.title.get_text(strip=True) != title:
        raise ValueError("title mismatch")
    dated = s.select_one("#shijian").get_text(strip=True)[:10]
    if s.select_one("meta[name=PubDate]")["content"] != dated:
        raise ValueError("different publication dates")
    hits = [
        a
        for a in s.select("a[href]")
        if re.search(r"\.xlsx?$", a["href"], re.IGNORECASE)
        and (p != "福建" or "人民币" in a.get_text(strip=True))
    ]
    (a,) = {v["href"]: v for v in hits}.values()
    if title.endswith("2019112") and m.replace("-", "") not in a.get_text(strip=True):
        raise ValueError("missing December caption")
    return dated, sha256(raw).hexdigest(), urljoin(url, a["href"]), path.stat().st_mtime


def inventory(folder):
    records = []
    for p, (host, section, pages) in REGIONS.items():
        start = f"https://{host}.pbc.gov.cn/{host}/{section}/"
        for i in range(1, pages + 1):
            directory = folder / f"{host}{i}.html"
            raw = directory.read_bytes()
            s = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
            for a in s.select("td.art_titjr a, td.art_titsj a, span.newslist_style a"):
                title = a.get_text(strip=True)
                m = observation(p, title)
                if not m or not "2015-01" <= m <= "2026-03":
                    continue
                listed = a.find_parent("td").get_text(strip=True)[-10:]
                k = a["href"].split("/")[-2]
                if not k.isdigit():
                    raise ValueError("unknown article")
                dated, h, url, stamp = article(
                    folder, start, host, a["href"], title, k, p, m
                )
                if not url.startswith(f"https://{host}.pbc.gov.cn/"):
                    raise ValueError("wrong host")
                path = folder / (host + "_" + k + Path(url).suffix.lower())
                day = max(link_date(k), link_date(url))
                if not h:
                    year_month, dd = url.split("/")[-4:-2]
                    day = max(
                        day, date.fromisoformat(year_month + "-" + dd).isoformat()
                    )
                meta = str(spreadsheet_day(path))
                fields = table(path, p, m)
                latest = max(stamp, path.stat().st_mtime, directory.stat().st_mtime)
                records.append(
                    {
                        "province": p,
                        "month": m,
                        "page": urljoin(start, a["href"]),
                        "listed": listed,
                        "dated": dated,
                        "link_day": day,
                        "metadata_day": meta,
                        "available": max(day, meta, dated, listed),
                        **fields,
                        "directory_hash": sha256(raw).hexdigest(),
                        "article_hash": h,
                        "attachment": url,
                        "file_hash": sha256(path.read_bytes()).hexdigest(),
                        "taken": datetime.fromtimestamp(latest, ZONE).isoformat(),
                    }
                )
    if (
        len(records) != 405
        or len({(r["province"], r["month"]) for r in records}) != 405
    ):
        raise ValueError("incomplete directory")
    return sorted(records, key=lambda r: (r["province"], r["month"]))


def render(folder):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(inventory(folder))
    return buf.getvalue().encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--copies", type=Path, required=True)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    data = render(args.copies)
    if args.create:
        with (ROOT / OUTPUT).open("xb") as f:
            f.write(data)
    if (ROOT / OUTPUT).read_bytes() != data:
        raise ValueError("different ledger")
    print(sha256(data).hexdigest())
