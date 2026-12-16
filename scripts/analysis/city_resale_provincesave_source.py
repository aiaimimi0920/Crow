"""Bind household deposits to the exact PBC copies used for provincial credit."""

import argparse
import csv
import io
import re
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT

from .city_resale_provinceflow import read
from .city_resale_provinceflow_source import ROOTS, scaled

OUTPUT = "docs/analysis/six-month/CITY_RESALE_PROVINCESAVE_SOURCES_20261215.csv"
LABELS = ("住户存款", "各项存款", "住户贷款", "各项贷款")
FIELDS = ("province", "month", "deposits", "all_deposits", "sha256")


def table(path, province, month):
    from python_calamine import CalamineWorkbook

    with CalamineWorkbook.from_path(str(path)) as book:
        rows = book.get_sheet_by_index(0).to_python()
    col = 1
    if province == "浙江":
        headers = [Decimal(str(v)) for v in rows[2][1:]]
        target = Decimal(month.replace("-", "."))
        if headers.count(target) != 1:
            raise ValueError("ambiguous month")
        col += headers.index(target)
    values = []
    for label in LABELS:
        (line,) = [
            row for row in rows if label in str(row[0]) and "注" not in str(row[0])
        ]
        if province == "浙江" and any(v not in ("", None) for v in line[col + 1 :]):
            raise ValueError("later balance in copy")
        if type(line[col]) not in (int, float):
            raise ValueError("missing numeric balance")
        values.append(scaled(line[col], province))
    return values


def balances(path, r):
    p = r["province"]
    if path.suffix in (".xlsx", ".xls"):
        return table(path, p, r["month"])
    if p != "湖北":
        raise ValueError("unexpected source")
    if path.suffix == ".pdf":
        import pymupdf

        with pymupdf.open(path) as book:
            if len(book) != 1:
                raise ValueError("unexpected pages")
            body = "".join(book[0].get_text().split())
        amount = r"([0-9]+\.[0-9]{2})"
    elif path.suffix == ".html":
        body = " ".join(
            BeautifulSoup(
                path.read_text(encoding="utf-8"), "html.parser"
            ).stripped_strings
        )
        amount = r"\s+([0-9]+\.[0-9]{1,2})(?=\s)"
    else:
        raise ValueError("unexpected format")
    out = []
    for label in LABELS:
        (v,) = re.findall(label + amount, body)
        out.append(scaled(v, p))
    return out


def extract(folder, r):
    base, _, prefix, attachment, _ = ROOTS[r["province"]]
    k = r["page"].split("/")[-2]
    if not k.isdigit() or r["page"] != base + k + "/index.html":
        raise ValueError("unknown article")
    path = folder / (prefix + k + ".html")
    if r["attachment"]:
        path = folder / (attachment + k + Path(r["attachment"]).suffix.lower())
    h = sha256(path.read_bytes()).hexdigest()
    if h != (r["file_hash"] or r["article_hash"]):
        raise ValueError(f"source changed: {path.name}")
    d, total, c, loans = balances(path, r)
    # Keep the published Zhejiang 2018-08 contradiction visible, never impute it.
    if min(d, total) <= 0 or (c, loans) != (r["household"], r["total"]):
        raise ValueError(f"incorrect balances: {path.name}")
    return r["province"], r["month"], d, total, h


def render(folder):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(FIELDS)
    count = 0
    for _, book in sorted(read().items()):
        for _, r in sorted(book.items()):
            if r["status"] == "ok":
                writer.writerow(extract(folder, r))
                count += 1
    if count != 399:
        raise ValueError("missing copies")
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
        raise ValueError("different deposit ledger")
    print(sha256(data).hexdigest())
