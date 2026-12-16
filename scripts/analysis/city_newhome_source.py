"""Transcribe the new-home table in pinned weekly reports, never the resale table."""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path

from .city_weekly_turnover import calendar

TARGETS = (
    "北京",
    "武汉",
    "温州",
    "广州",
    "深圳",
    "济南",
    "青岛",
    "成都",
    "福州",
    "厦门",
    "无锡",
    "惠州",
    "泉州",
    "扬州",
    "岳阳",
    "韶关",
    "遵义",
)
FIELDS = ("month", "code", "page", *TARGETS)
HEADER = "城市本周成交周环比周同比月累计值月同比年累计值年同比"
ROW = re.compile(
    r"(\d+\.\d) -?\d+% (-?\d+)% \d+\.\d (-?\d+)% (?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d)? (-?\d+)%"
)
TUPLE = re.compile(r"(\d+\.\d)/(-?\d+)/(-?\d+)/(-?\d+)")


def extract(pages: list[str]) -> tuple[int, dict]:
    found: dict[str, str] = {}
    start = 0
    header = False
    for page, text in enumerate(pages, 1):
        if page <= 3:
            continue
        for line in text.splitlines():
            raw = " ".join(unicodedata.normalize("NFKC", line).split())
            compact = raw.replace(" ", "")
            if compact.endswith("城新房成交明细(万平方米)"):
                if start:
                    raise ValueError("duplicate table")
                start = page
                continue
            if not start:
                continue
            if "城二手房成交明细" in compact:
                if not header or not found:
                    raise ValueError("missing new-home header or rows")
                return start, found
            if compact == HEADER:
                header = True
                continue
            city, _, numbers = raw.partition(" ")
            if not header or city not in TARGETS:
                continue
            if city in found:
                raise ValueError("duplicate new-home city")
            match = ROW.fullmatch(numbers)
            if match:
                found[city] = "/".join(match.groups()) if float(match[1]) else "zero"
            elif "-" in numbers.split() or len(numbers.split()) < 7:
                found[city] = "missing"
            else:
                raise ValueError(f"unrecognized new-home row: {city}")
    raise ValueError("missing new-home table boundary")


def transcribe(
    raw: bytes, folder: Path, read_pages: Callable[[bytes], list[str]]
) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(
        out, fieldnames=FIELDS, lineterminator="\n", restval="absent"
    )
    writer.writeheader()
    for r in csv.DictReader(io.StringIO(raw.decode()), strict=True):
        if r["status"] != "selected":
            continue
        code = r["url"].split("_")[1]
        if not re.fullmatch(r"AP\d{18}", code):
            raise ValueError("invalid pinned code")
        data = (folder / f"H3_{code}_1.pdf").read_bytes()
        if sha256(data).hexdigest() != r["sha256"]:
            raise ValueError("wrong weekly edition")
        page, values = extract(read_pages(data))
        writer.writerow(
            {"month": r["listed"][:7], "code": code, "page": page, **values}
        )
    result = out.getvalue()
    load(raw, result.encode())
    return result


def parse(value: str) -> dict | None:
    if value in ("absent", "missing", "zero"):
        return None
    match = TUPLE.fullmatch(value)
    if not match:
        raise ValueError("invalid flow tuple")
    area = float(match[1])
    week, month, year = map(int, match.groups()[1:])
    if not 0 < area < float("inf") or min(week, month, year) < -100:
        raise ValueError("invalid flow range")
    return {"area": area, "week": week, "month": month, "year": year}


def load(raw: bytes, extra: bytes) -> dict:
    schedule = calendar(raw)
    reader = csv.DictReader(io.StringIO(extra.decode()), strict=True)
    if reader.fieldnames != list(FIELDS):
        raise ValueError("unexpected new-home fields")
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
        ):
            raise ValueError("unmatched new-home edition")
        result[key] = {
            **entry,
            "page": int(r["page"]),
            "cities": {k: parse(r[k]) for k in TARGETS},
        }
    if result.keys() != schedule.keys():
        raise ValueError("incomplete new-home schedule")
    return result
