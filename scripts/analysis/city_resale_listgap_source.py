"""Re-extract city listing stocks and same-month resale flows from frozen PDFs."""

import csv
import json
import re
from io import BytesIO, StringIO

from src.analysis.six_month.__main__ import ROOT

from .city_resale_monthly_source import CITIES, table
from .run_city_regime import _verified
from .run_city_resale_borrow import clock
from .run_city_resale_monthly import SOURCE, SOURCE_SHA
from .run_city_search_pressure import sources

HEADER = "百城二手房挂牌量同比变化表（万套）" + "城市等级城市挂牌量同比" * 2
COLUMNS = [
    "month",
    "city",
    "listing",
    "page",
    "units",
    "stock_yoy",
    "area_id",
    "area_page",
    "kind",
    "area",
    "mom",
    "yoy",
    "public_by",
    "acquired",
]


def stock(raw, month):
    import pymupdf
    from pypdf import PdfReader

    with pymupdf.open(stream=raw, filetype="pdf") as pdf:
        pages = [p.get_text() for p in pdf]
    if not re.search(
        r"2025年0?" + str(int(month[-2:])) + "月百城二手房市场月报",
        "".join(pages[0].split()),
    ):
        raise ValueError("wrong listing month")
    (start,) = [j for j, s in enumerate(pages) if HEADER in "".join(s.split())]
    other = PdfReader(BytesIO(raw))
    rows = {}
    for i in (start, start + 1):
        text = pages[i]
        alt = other.pages[i].extract_text()
        if i == start and "挂牌量同比变化表（万套）" not in "".join(alt.split()):
            raise ValueError("wrong stock units")
        for city in sorted(CITIES):
            key = re.escape(city) + r"\s+(\d+(?:\.\d+)?)\s+([-+]?\d+(?:\.\d+)?)%"
            hits = re.findall(r"(?m)^" + key + r"\s*$", text)
            if hits != re.findall(key, alt):
                raise ValueError(f"listing disagreement {month} {city}")
            if not hits:
                continue
            if len(hits) != 1 or city in rows:
                raise ValueError("repeated city")
            rows[city] = (i + 1, *hits[0])
    if rows.keys() != CITIES - {"韶关"}:
        raise ValueError(f"review listing coverage: {month} {sorted(rows)}")
    return rows


def narrative(text, month):
    month_no = str(int(month[-2:]))
    section = "".join(text.split()).split("1.2二手房：")[-1]
    key = "具体而言，一线城市中，" + month_no + "月北京二手房成交面积"
    if section.count(key) != 1 or "18城二手房成交面积" not in section:
        raise ValueError("missing monthly resale section")
    para = (
        ("北京" + section.split(key)[1]).split("三四线城市中")[0].split("从累计来看")[0]
    )
    rate = r"(上升|增长|下降)(\d+(?:\.\d+)?)%"
    pattern = (
        "(" + "|".join(sorted(CITIES)) + r")市?环比" + rate + r"，(?:但)?同比" + rate
    )

    def signed(word, x):
        return ("-" if word == "下降" else "") + x

    matches = re.findall(pattern, para)
    if len(matches) != 4 or len({m[0] for m in matches}) != 4:
        raise ValueError("unexpected prose coverage")
    return {k: ("", signed(u, x), signed(v, y)) for k, u, x, v, y in matches}


def flow(raw, report, month):
    import pymupdf
    from pypdf import PdfReader

    pdf = PdfReader(BytesIO(raw))
    with pymupdf.open(stream=raw, filetype="pdf") as doc:
        if report["status"] == "matched":
            i = report["page"] - 1
            item = table(doc[i].get_text("words"), report["title"])
            if (
                item != {k: report[k] for k in ("month", "vendor", "rows")}
                or item["vendor"] != "同花顺"
            ):
                raise ValueError("monthly area table drift")
            alt = "".join(pdf.pages[i].extract_text().split())
            out = {}
            for city, (level, mom, yoy) in item["rows"].items():
                if city + level + mom + yoy not in alt or not all(
                    x.endswith("%") for x in (mom, yoy)
                ):
                    raise ValueError("area disagreement")
                out[city] = (level, mom[:-1], yoy[:-1])
            return i + 1, "table", out
        if report["status"] != "no_verified_text_table" or month not in (
            "2025-08",
            "2025-11",
        ):
            raise ValueError("unreviewed prose")
        caption = "".join(doc[7].get_text().split()).split("图表8.")[-1]
        if "资料来源：同花顺，中银证券" not in caption:
            raise ValueError("unexpected report attribution")
        rows = narrative(doc[6].get_text(), month)
        if rows != narrative(pdf.pages[6].extract_text(), month):
            raise ValueError("prose disagreement")
        return 7, "text", rows


def extract(listings, areas):
    reports, _ = sources()
    catalog = json.loads(_verified(ROOT / SOURCE, SOURCE_SHA))["reports"]
    by_month = {}
    for r in catalog:
        if m := re.match(r"房地产行业2025年(\d+)月月报", r["title"]):
            month = f"2025-{int(m[1]):02}"
            if month in by_month:
                raise ValueError("duplicate monthly report")
            by_month[month] = r
    stream = StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(COLUMNS)
    for r in reports:
        month = r["observation_month"]
        if month not in by_month or r["status"] == "image":
            continue
        a = by_month[month]
        availability = max(r["public_by"], clock(a))
        acquired = max(r["downloaded_at"], a["html"][0], a["pdf"][0])
        stock_rows = stock(
            _verified(listings / (r["code"] + ".pdf"), r["sha256"]), month
        )
        i, kind, volumes = flow(
            _verified(areas / (a["id"] + ".pdf"), a["pdf"][1]), a, month
        )
        for k in sorted(stock_rows.keys() & volumes.keys()):
            writer.writerow(
                [
                    month,
                    k,
                    r["code"],
                    *stock_rows[k],
                    a["id"],
                    i,
                    kind,
                    *volumes[k],
                    availability,
                    acquired,
                ]
            )
    return stream.getvalue()
