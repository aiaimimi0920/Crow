"""Capture the historical columns as dated copies, not a backfilled series."""

import argparse
import csv
import io
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT

from .city_resale_provinceflow_source import scaled
from .city_resale_provincesave import load

OUTPUT = "docs/analysis/six-month/CITY_RESALE_ZJVINTAGE_SOURCES_20261215.csv"
AMOUNTS = ("short", "long", "household", "total", "d", "a")
HEADER = ("report", "month", "available", *AMOUNTS, "state", "sha256")


def state(v):
    if min(v.values()) <= 5 or not (
        v["d"] < v["a"] - 10 and v["household"] < v["total"] - 10
    ):
        return "order"
    if abs(v["short"] + v["long"] - v["household"]) > 2:
        return "sum"
    return "ok"


def columns(rows, month):
    y, n = map(int, month.split("-"))
    labels = [Decimal(str(v)) for v in rows[2][1:]]
    if labels[-12:] != [Decimal(y) + Decimal(i) / 100 for i in range(1, 13)]:
        raise ValueError("unexpected headers")

    def index(label):
        (i,) = [
            i
            for i, row in enumerate(rows)
            if label in str(row[0]) and "注" not in str(row[0])
        ]
        return i

    h = index("住户贷款")
    if "短期贷款" not in rows[h + 1][0] or "中长期贷款" not in rows[h + 2][0]:
        raise ValueError("wrong borrower")
    data = [
        rows[j]
        for j in (
            h + 1,
            h + 2,
            h,
            index("各项贷款"),
            index("住户存款"),
            index("各项存款"),
        )
    ]
    result: dict[str, dict] = {}
    for i, label in enumerate(labels, 1):
        col = [line[i] for line in data]
        if label not in labels[-12:]:
            raise ValueError("unexpected month")
        m = f"{label:.2f}".replace(".", "-")
        if m > month:
            if any(v not in (None, "") for v in col):
                raise ValueError("future data")
            continue
        if any(type(x) not in (int, float) for x in col):
            raise ValueError((month, m, "nonnumeric balance"))
        v = {k: scaled(x, "浙江") for k, x in zip(AMOUNTS, col, strict=True)}
        if result.setdefault(m, v) != v:
            raise ValueError("conflicting duplicate")
    if len(result) != n:
        raise ValueError("incomplete year")
    return result


def extract(folder, r):
    from python_calamine import CalamineWorkbook

    k = r["page"].split("/")[-2]
    if not k.isdigit():
        raise ValueError("wrong article")
    path = folder / ("z" + k + ".xls")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != r["file_hash"]:
        raise ValueError("wrong copy")
    with CalamineWorkbook.from_filelike(io.BytesIO(raw)) as book:
        data = columns(book.get_sheet_by_index(0).to_python(), r["month"])
    if any(data[r["month"]][k] != r[k] for k in ("household", "total", "d", "a")):
        raise ValueError("anchor differs")
    for m, v in sorted(data.items()):
        yield {
            "report": r["month"],
            "month": m,
            "available": r["available"],
            **v,
            "state": state(v),
            "sha256": r["file_hash"],
        }


def render(folder):
    buf = io.StringIO(newline="")
    out = csv.DictWriter(buf, fieldnames=HEADER, lineterminator="\n")
    out.writeheader()
    for _, r in sorted(load()["浙江"].items()):
        out.writerows(extract(folder, r))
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
        raise ValueError("different vintage ledger")
    print(sha256(data).hexdigest())
