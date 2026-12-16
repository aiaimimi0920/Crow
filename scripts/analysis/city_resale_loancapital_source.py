"""Bind Zhejiang maturity columns to verified PROVINCEFLOW vintages."""

import argparse
import csv
import io
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT

from .city_resale_cashgeo_source import tidy
from .city_resale_loanpair_source import reconcile
from .city_resale_provinceflow import read
from .city_resale_provinceflow_source import scaled, spreadsheet

OUTPUT = "docs/analysis/six-month/CITY_RESALE_LOANCAPITAL_SOURCES_20261216.csv"
FIELDS = ("month", "file_hash", "household", "short", "long")


def parts(rows, m):
    header = [Decimal(str(v)) for v in rows[2][1:]]
    target = Decimal(m.year) + Decimal(m.month) / 100
    if header.count(target) != 1 or header[-12:] != [
        Decimal(m.year) + Decimal(i) / 100 for i in range(1, 13)
    ]:
        raise ValueError("ambiguous month")
    col = 1 + header.index(target)
    labels = [tidy(r[0]) if r else "" for r in rows]
    (i,) = [j for j, s in enumerate(labels) if "住户贷款" in s]
    if not labels[i + 1].startswith("（1）短期贷款") or not labels[i + 2].startswith(
        "（2）中长期贷款"
    ):
        raise ValueError("missing maturity split")
    values = []
    for row in rows[i : i + 3]:
        if type(row[col]) not in (int, float) or any(
            x not in ("", None) for x in row[col + 1 :]
        ):
            raise ValueError("unavailable or later balance")
        values.append(scaled(row[col], "浙江"))
    reconcile(values)
    return values


def render(folder):
    from python_calamine import CalamineWorkbook

    ledger = read()["浙江"]
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(FIELDS)
    for m, r in sorted(ledger.items()):
        key = r["page"].split("/")[-2]
        if not key.isdigit() or r["scope"] != "all" or r["status"] != "ok":
            raise ValueError("wrong vintage")
        path = folder / ("z" + key + ".xls")
        if sha256(path.read_bytes()).hexdigest() != r["file_hash"] or spreadsheet(
            path, "浙江", "", r["month"]
        ) != [r["household"], r["total"]]:
            raise ValueError("changed workbook")
        with CalamineWorkbook.from_path(str(path)) as wb:
            values = parts(wb.get_sheet_by_index(0).to_python(), m)
        if values[0] != r["household"]:
            raise ValueError("unmatched household total")
        writer.writerow([r["month"], r["file_hash"], *values])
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
        raise ValueError("different maturity ledger")
    print(sha256(data).hexdigest())
