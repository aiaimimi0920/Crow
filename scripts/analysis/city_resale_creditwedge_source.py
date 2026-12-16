"""General loan rates from the exact PDF versions in the housing rate register."""

import argparse
import csv
import re
from decimal import Decimal
from hashlib import sha256
from io import StringIO
from pathlib import Path

from .city_resale_mortgagecost import register
from .city_resale_mortgagecost_source import CSV, raw
from .run_city_regime import _verified
from .run_city_resale_mortgagecost import SOURCE_SHA

TABLE = CSV.with_name("CITY_RESALE_CREDITWEDGE_SOURCES_20261215.csv")
FIELDS = (
    "quarter",
    "page",
    "general_pct",
    "housing_pct",
    "spread_bp",
    "strict",
    "pdf_sha256",
)


def extract(pages, quarter):
    matches = []
    for i, text in enumerate(pages, 1):
        page = str(i)
        if quarter == "2013Q3" and i == 13:
            if not pages[11].endswith("其中，一") or not text.startswith(
                "7般贷款加权平均利率为"
            ):
                raise ValueError("unrecognized split heading")
            text = "一" + text[1:]
            page = "12-13"
        for rate in re.findall(r"一般贷款加权平均利率为?(\d\.\d\d)", text):
            matches.append((page, rate))
    if len({v for _, v in matches}) != 1:
        raise ValueError((quarter, matches))
    return matches[0]


def rebuild(folder):
    import pymupdf

    prior = register(_verified(CSV, SOURCE_SHA))
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    for row in prior.values():
        q = row["quarter"]
        data, stamp = raw(folder, q + ".pdf", row["pdf"])
        if sha256(data).hexdigest() != row["pdf_sha256"] or stamp > row["retrieved"]:
            raise ValueError("different PDF version")
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            pages = ["".join(doc[i].get_text().split()) for i in range(17)]
        page, rate = extract(pages, q)
        writer.writerow(
            {
                "quarter": q,
                "page": page,
                "general_pct": rate,
                "housing_pct": row["rate_pct"],
                "spread_bp": row["bp"] - int(100 * Decimal(rate)),
                "strict": row["strict"],
                "pdf_sha256": row["pdf_sha256"],
            }
        )
    return out.getvalue().encode()


def rates(prior, data):
    general, spread = {}, {}
    for (month, row), entry in zip(
        prior.items(), csv.DictReader(StringIO(data.decode())), strict=True
    ):
        if (
            not entry["page"]
            or any(row[k] != entry[k] for k in ("quarter", "strict", "pdf_sha256"))
            or row["rate_pct"] != entry["housing_pct"]
        ):
            raise ValueError("unmatched paired release")
        value = Decimal(entry["general_pct"])
        if value <= 0 or value.as_tuple().exponent != -2:
            raise ValueError("unexpected rate precision")
        bp = int(100 * value)
        if row["bp"] - bp != int(entry["spread_bp"]):
            raise ValueError("inconsistent spread")
        general[month] = {**row, "bp": bp}
        spread[month] = {**row, "bp": row["bp"] - bp}
    return {"H": prior, "G": general, "W": spread}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--copies", type=Path, required=True)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    result = rebuild(args.copies)
    rates(register(_verified(CSV, SOURCE_SHA)), result)
    if args.create:
        with TABLE.open("xb") as f:
            f.write(result)
    if result != TABLE.read_bytes():
        raise ValueError("different general rates")
    print(sha256(result).hexdigest())
