"""Extract only the originally released month's combined-currency city balances."""

import argparse
import csv
import json
import re
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote
from zipfile import ZipFile

from . import city_beijing_credit_source as bj
from . import city_xiamen_credit_source as xm
from .city_resale_provinceflow_source import ZONE, stamp
from .run_city_regime import _verified
from .run_city_resale_localbank import BJ, XM, calendar

ORIGINALS = {
    "北京": (BJ, "b5b48ca7e3a7e0e702c89396ac2eb949779ba7b0e5f44d64caaf9f1ea0833d2b"),
    "厦门": (XM, "f0d21fe67d489cae9e87fa7abeab9918d716515446a51df4bdd09216389696db"),
}
FIELDS = (
    "city",
    "month",
    "deposits",
    "loans",
    "home_deposits",
    "home_loans",
    "home_long",
    "file_day",
    "public_by",
    "sha256",
    "extracted_at",
)


def metadata(raw):
    if raw.startswith(b"PK"):
        with ZipFile(BytesIO(raw)) as z:
            xml = z.read("docProps/core.xml").decode()
        dates = re.findall(r"<dcterms:(?:created|modified)[^>]*>([^<]+)<", xml)
        return max(map(stamp, dates))
    if raw.startswith(b"%PDF"):
        from pypdf import PdfReader

        pdf = PdfReader(BytesIO(raw))
        return max(
            stamp(v)
            for k, v in pdf.metadata.items()
            if k in ("/CreationDate", "/ModDate")
        )
    from olefile import OleFileIO

    with OleFileIO(BytesIO(raw)) as doc:
        meta = doc.get_metadata()
    return max(
        x.replace(tzinfo=timezone.utc).astimezone(ZONE).date()
        for x in (meta.create_time, meta.last_saved_time)
        if x
    )


def hundredths(v):
    if type(v) not in (int, float) or not 0 < v < 1000000:
        raise ValueError("invalid combined currency value")
    return int((Decimal(str(v)) * 100).to_integral_value(rounding=ROUND_HALF_UP))


def amounts(t, col):
    labels = ["".join(str(r[0]).split()) for r in t]

    def pick(label):
        (i,) = [i for i, s in enumerate(labels) if label in s]
        return hundredths(t[i][col])

    def total(kind):
        a, b, c = (pick(part + kind) for part in ("各项", "境内", "境外"))
        if abs(a - b - c) > 1 or not b > pick("住户" + kind):
            raise ValueError("combined balance does not reconcile")
        return a

    (start,) = [i for i, s in enumerate(labels) if s.endswith("住户贷款")]
    end = next(i for i in range(start + 1, len(t)) if labels[i].endswith("中长期贷款"))
    loan = pick("住户贷款")
    long = hundredths(t[end][col])
    if (
        not labels[start + 1].endswith("短期贷款")
        or abs(loan - long - hundredths(t[start + 1][col])) > 1
    ):
        raise ValueError("household loan split")
    return total("存款"), total("贷款"), pick("住户存款"), loan, long


def parse(raw, k, m, prior):
    from python_calamine import CalamineWorkbook

    if k == "厦门":
        if xm.balance(raw, m) != prior:
            raise ValueError("changed Xiamen RMB reference")
        if m in xm.PDF:
            # First-page combined-currency column, locked by xm.balance.
            return {
                "2016-01": (895933, 765568, 214062, 285389, 230376),
                "2016-03": (908019, 786895, 217987, 292985, 238037),
            }[m]
        wb = CalamineWorkbook.from_filelike(BytesIO(raw))
        (t,) = [
            s.to_python()
            for s in map(wb.get_sheet_by_name, wb.sheet_names)
            if s.end and s.end[1] == 3
        ]
        return amounts(t, 1)
    modern = raw.startswith(b"PK")
    if bj.extract(bj.table(raw, modern), m)["rmb_long_hundredths_yi"] != prior:
        raise ValueError("changed Beijing RMB reference")
    wb = CalamineWorkbook.from_filelike(BytesIO(raw))
    t = wb.get_sheet_by_name("存贷款--本外币表").to_python()
    y, month = map(int, m.split("-"))
    unit = "".join("".join(str(v) for v in t[1]).split())
    if m >= "2025-01":
        if (
            t[0][0] != "北京市金融机构本外币信贷收支表"
            or unit != "单位:亿元人民币"
            or t[2] != ["项目", *(y + j / 100 for j in range(1, 13))]
            or any(v != "" for row in t[3:] for v in row[month + 1 :])
        ):
            raise ValueError("unexpected Beijing year layout")
        return amounts(t, month)
    if (
        t[0][0] != "北京市中外资金融机构本外币存贷款主要项目表"
        or t[2][1] != "月末余额"
        or unit
        not in (f"{y}年{month}月单位:亿元人民币", f"{y}年{month:02d}月单位:亿元人民币")
    ):
        raise ValueError("unexpected Beijing monthly layout")
    return amounts(t, 1)


def collect(beijing, xiamen):
    rows = []
    for k, (path, digest) in ORIGINALS.items():
        records = json.loads(_verified(path, digest))["sources"]
        dates = calendar(records, "publication_proxy")
        for r, (d, prior) in zip(records, dates.values(), strict=True):
            m = r["observation_month"]
            u = r["attachment_url"]
            buf = bj.read(beijing, unquote(u)) if k == "北京" else xm.read(xiamen, u)
            if sha256(buf).hexdigest() != r["attachment_sha256"]:
                raise ValueError("wrong original")
            values = parse(buf, k, m, prior)
            saved = metadata(buf)
            rows.append(
                (k, m, *values, str(saved), str(max(saved, d)), r["attachment_sha256"])
            )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for name in ("beijing", "xiamen", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    facts = collect(args.beijing, args.xiamen)
    now = datetime.now(ZONE).isoformat()
    with args.output.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(FIELDS)
        writer.writerows((*row, now) for row in facts)
    print(len(facts), now, sha256(args.output.read_bytes()).hexdigest())
