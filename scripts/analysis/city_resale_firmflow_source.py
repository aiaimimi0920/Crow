"""Re-extract two sector rows, keeping the existing report and month bindings."""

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

OUTPUT = "docs/analysis/six-month/CITY_RESALE_FIRMFLOW_SOURCES_20261215.csv"
FIELDS = ("province", "month", "deposits", "loans", "loan_label", "sha256")
DEPOSIT = "非金融企业存款"
LOANS = ("非金融企业及机关团体贷款", "企（事）业单位贷款")


def spreadsheet(path, province, month):
    from python_calamine import CalamineWorkbook

    with CalamineWorkbook.from_path(str(path)) as wb:
        rows = wb.get_sheet_by_index(0).to_python()
    col = 1
    if province == "浙江":
        headers = [Decimal(str(x)) for x in rows[2][1:]]
        target = Decimal(month.replace("-", "."))
        if headers.count(target) != 1:
            raise ValueError("ambiguous month")
        col += headers.index(target)

    def lookup(labels):
        (match,) = [
            (label, row)
            for label in labels
            for row in rows
            if re.sub(r"\s+", "", str(row[0])).startswith("2." + label)
        ]
        label, row = match
        if type(row[col]) not in (int, float) or (
            province == "浙江" and any(v not in ("", None) for v in row[col + 1 :])
        ):
            raise ValueError("wrong sector column")
        return scaled(row[col], province), label

    d, _ = lookup((DEPOSIT,))
    f, label = lookup(LOANS)
    return d, f, label


def hubei(path):
    if path.suffix == ".html":
        body = " ".join(
            BeautifulSoup(
                path.read_text(encoding="utf-8"), "html.parser"
            ).stripped_strings
        )
        amount = r"\s+([0-9]+\.[0-9]{1,2})(?=\s)"
    elif path.suffix == ".pdf":
        import pymupdf

        with pymupdf.open(path) as book:
            if len(book) != 1:
                raise ValueError("unexpected page count")
            body = "".join(book[0].get_text().split())
        amount = r"([0-9]+\.[0-9]{2})"
    else:
        raise ValueError("unknown copy type")

    def lookup(label):
        (x,) = re.findall(label + amount, body)
        return scaled(x, "湖北")

    return lookup(DEPOSIT), lookup(LOANS[0]), LOANS[0]


def extract(folder, r):
    p = r["province"]
    base, _, prefix, attach, _ = ROOTS[p]
    k = r["page"].split("/")[-2]
    if not k.isdigit() or r["page"] != base + k + "/index.html":
        raise ValueError("invalid page")
    name = (
        attach + k + Path(r["attachment"]).suffix.lower()
        if r["attachment"]
        else prefix + k + ".html"
    )
    path = folder / name
    digest = sha256(path.read_bytes()).hexdigest()
    if digest != (r["file_hash"] or r["article_hash"]):
        raise ValueError("copy changed: " + name)
    if path.suffix in (".xlsx", ".xls"):
        data = spreadsheet(path, p, r["month"])
    elif p == "湖北":
        data = hubei(path)
    else:
        raise ValueError("unexpected format")
    return p, r["month"], *data, digest


def render(folder):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(FIELDS)
    for _, book in sorted(read().items()):
        for _, r in sorted(book.items()):
            if r["status"] == "ok":
                writer.writerow(extract(folder, r))
    if len(buf.getvalue().splitlines()) != 400:
        raise ValueError("missing sector data")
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
        raise ValueError("sector ledger mismatch")
    print(sha256(data).hexdigest())
