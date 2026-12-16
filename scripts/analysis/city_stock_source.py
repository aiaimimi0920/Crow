"""Transcribe printed commodity-property inventory facts and preserve report clocks."""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from collections.abc import Callable
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from .city_volume_chain import chains, facts
from .city_weekly_turnover import CITIES, FIELDS, calendar

NAMES = ("北京", "广州", "深圳", "温州", "福州", "厦门", "泉州")
COLUMNS = ("month", "code", "page", "vendor", *NAMES)
HEADER = (
    "城市可售面积(万方)同比去年同期3个月移动日均成交面积(万方)去化周期(月)同期增减(月)"
)
VALUE = re.compile(r"(\d+)/(-?\d+)/(\d+\.\d)/(\d+\.\d)")


def parse(text: str) -> dict | None:
    if text in ("missing", "absent", "zero"):
        return None
    match = VALUE.fullmatch(text)
    if not match:
        raise ValueError("invalid inventory tuple")
    stock, growth, daily, months = map(Decimal, match.groups())
    if min(stock, daily, months) <= 0 or growth < -100:
        raise ValueError("invalid inventory bounds")
    # Daily sales and months both have one decimal place, stock has none.
    half = Decimal("0.05")
    if stock + Decimal("0.5") < 30 * (daily - half) * (
        months - half
    ) or stock - Decimal("0.5") > 30 * (daily + half) * (months + half):
        raise ValueError("inconsistent stock and months")
    return {
        "stock": int(stock),
        "yoy": int(growth),
        "daily_tenths": int(10 * daily),
        "months_tenths": int(10 * months),
    }


def extract(pages: list[str]) -> tuple[int, str, dict]:
    found: dict[str, str] = {}
    start = 0
    header = ""
    for page, text in enumerate(pages, 1):
        if page <= 3:
            continue
        for line in text.splitlines():
            raw = " ".join(unicodedata.normalize("NFKC", line).split())
            compact = raw.replace(" ", "")
            if compact.endswith("重点城市商品房库存及去化周期"):
                if start:
                    raise ValueError("duplicate inventory table")
                start = page
                continue
            if not start:
                continue
            if header != HEADER:
                header += compact
                if not HEADER.startswith(header):
                    raise ValueError("unexpected inventory header")
                continue
            if compact.startswith("来源:"):
                vendor = compact[3:].split(",")[0].lower()
                if vendor not in ("wind", "ifind") or not found:
                    raise ValueError("invalid stock vendor or empty table")
                return start, vendor, found
            city, _, numbers = raw.partition(" ")
            if city not in NAMES:
                continue
            if city in found or len(numbers.split()) != 5:
                raise ValueError("ambiguous inventory row")
            a, b, c, d, _ = numbers.split()
            if "-" in (a, b, c, d):
                found[city] = "missing"
            elif c == "0.0":
                found[city] = "zero"
            else:
                if not b.endswith("%") or not re.fullmatch(
                    r"\d+|\d{1,3}(?:,\d{3})+", a
                ):
                    raise ValueError("invalid inventory units")
                value = "/".join([a.replace(",", ""), b[:-1], c, d])
                parse(value)
                found[city] = value
    raise ValueError("missing inventory table boundary")


def transcribe(
    raw: bytes, folder: Path, read_pages: Callable[[bytes], list[str]]
) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(
        out, fieldnames=COLUMNS, lineterminator="\n", restval="absent"
    )
    writer.writeheader()
    for r in csv.DictReader(io.StringIO(raw.decode()), strict=True):
        if r["status"] != "selected":
            continue
        code = r["url"].split("_")[1]
        if not re.fullmatch(r"AP\d{18}", code):
            raise ValueError("invalid stock source")
        data = (folder / f"H3_{code}_1.pdf").read_bytes()
        if sha256(data).hexdigest() != r["sha256"]:
            raise ValueError("wrong weekly edition")
        page, vendor, values = extract(read_pages(data))
        writer.writerow(
            {
                "month": r["listed"][:7],
                "code": code,
                "page": page,
                "vendor": vendor,
                **values,
            }
        )
    return out.getvalue()


def load(raw: bytes, chain: bytes, extra: bytes) -> dict:
    schedule = calendar(raw)
    chains(chain, schedule)
    weeks = {
        r["url"].split("_")[1]: r
        for r in facts(chain, FIELDS[:7] + ("vendor", "week_end"), CITIES)
    }
    reader = csv.DictReader(io.StringIO(extra.decode()), strict=True)
    if reader.fieldnames != list(COLUMNS):
        raise ValueError("unexpected inventory columns")
    result = {}
    for r in reader:
        key = r["month"]
        entry = schedule.get(key)
        if (
            None in r
            or None in r.values()
            or not entry
            or key in result
            or r["code"] != entry["code"]
            or not re.fullmatch("[1-9][0-9]*", r["page"])
            or r["vendor"] != weeks[entry["code"]]["vendor"]
        ):
            raise ValueError("unmatched inventory edition")
        result[key] = {
            **entry,
            "vendor": r["vendor"],
            "cities": {k: parse(r[k]) for k in NAMES},
        }
    if result.keys() != schedule.keys():
        raise ValueError("missing inventory edition")
    return result
