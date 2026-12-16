"""Read the individual signed-sales month and audit, never substitute, the YTD figure."""

import re
from datetime import date
from decimal import Decimal

from src.analysis.six_month.contracts import add_months

from .city_resale_landentry_source import ISSUERS, catalog, document, write

SHEET = "docs/analysis/six-month/CITY_RESALE_LANDORDERS_SOURCES_20261216.json"
BOOKS = {**ISSUERS, "ps": ("600048", "9900000161", "保利", "2012-01", 172)}
RECORD = re.compile(
    r"(?:销售|签约)面积(?:为|约|为约)?(\d+(?:\.\d{1,2})?)万平方米.{0,30}?(?:销售|签约)金额(?:为|约|为约)?(\d+(?:\.\d{1,2})?)亿元"
)


def figures(row):
    fields = [Decimal(q) for q in row]
    if min(fields) <= 0:
        raise ValueError("invalid sales figure")
    return [int(q * 100) for q in fields], [
        10 ** (q.as_tuple().exponent + 2) for q in fields
    ]


def parse(text, period):
    compact = text.replace(",", "")
    head = re.search(f"{period.year}年0?{period.month}月", compact[:320])
    records = list(RECORD.finditer(compact))
    if (
        not head
        or len(records) != (1 if period.month == 1 else 2)
        or head.end() > records[0].start()
    ):
        raise ValueError(("unverified monthly order", str(period), len(records)))
    monthly, step = figures(records[0].groups())
    running, precision = figures(records[-1].groups())
    return {
        "month": str(period)[:7],
        "sales": monthly,
        "step": step,
        "ytd": running,
        "precision": precision,
    }


def mismatch(row, prior):
    if not prior or row["month"].endswith("-01"):
        return None
    diff = []
    for i in range(2):
        residual = row["ytd"][i] - row["sales"][i] - prior["ytd"][i]
        tolerance = row["precision"][i] + row["step"][i] + prior["precision"][i]
        diff.append(residual if 2 * abs(residual) > tolerance else 0)
    return diff


def extract(root):
    data = {}
    for tag, (code, org, company, first, count) in BOOKS.items():
        pages, records = catalog(root, tag, code, org, count)
        reports = {}
        prior = None
        for i, (day, ref, title) in enumerate(records):
            month = add_months(date.fromisoformat(first + "-01"), i)
            if day[:7] != str(month)[:7] or "销售" not in title:
                raise ValueError("monthly gap")
            meta, text = document(root, day, ref, code)
            if company not in text:
                raise ValueError("wrong issuer")
            r = parse(text, add_months(month, -1))
            reports[day] = {
                **meta,
                "title": title,
                **r,
                "discrepancy": mismatch(r, prior),
            }
            prior = r
        data[tag] = {
            "stock": code + "," + org,
            "searchkey": "销售",
            "pages": pages,
            "reports": reports,
        }
    return data


if __name__ == "__main__":
    write(SHEET, extract)
