"""Extract only allowed SPB city rows from archived monthly HTML and its directory."""

import json
import re
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from bs4 import BeautifulSoup

from src.analysis.six_month.contracts import HOLDOUT_CITIES

NAMES = {"快递业务量": "sent", "快递业务收入": "revenue", "快递处理量": "handled"}


def month(title):
    match = re.fullmatch(
        r"国家邮政局公布(20\d\d)年(上半年|一季度|(?:1-)?\d+月份?)?邮政行业运行情况",
        title,
    )
    if not match:
        raise ValueError(title)
    year, part = match.groups()
    n = {None: 12, "上半年": 6, "一季度": 3}.get(part)
    if not n:
        n = int(part.split("-")[-1].split("月")[0])
    return date(int(year), n, 1).isoformat()[:7]


def clean(s):
    return "".join(s.split())


def interval(value, scale):
    if not re.fullmatch(r"\d+(?:\.\d+)?", value):
        raise ValueError("invalid amount")
    x = Decimal(value)
    step = Decimal(1).scaleb(x.as_tuple().exponent)
    # Endpoints in hundredths of 10,000 items or yuan.
    bounds = [(2 * x + i * step) * scale * 50 for i in (-1, 1)]
    if not all(v > 0 and int(v) == v for v in bounds):
        raise ValueError("unexpected precision")
    return list(map(int, bounds))


def table(t, allowed):
    lines = t.select("tr")
    header = clean(lines[0].get_text())
    m = re.fullmatch(
        r"(排名城市(快递业务量|快递处理量|快递业务收入)（([万亿])([件元])）)\1", header
    )
    if not m or len(lines) != 26:
        raise ValueError("unknown SPB city table")
    _, label, unit, kind = m.groups()
    if (kind == "元") != (label == "快递业务收入"):
        raise ValueError("mismatched units")
    rows = {}
    for i, line in enumerate(lines[1:], 1):
        cells = line.select("td")
        if len(cells) != 6:
            raise ValueError("malformed city row")
        for j in (0, 3):
            k = clean(cells[j + 1].get_text()).removesuffix("市")
            if k not in allowed:
                continue
            if k in rows or clean(cells[j].get_text()) != str(i + (25 if j else 0)):
                raise ValueError("duplicate or misaligned city")
            rows[k] = interval(
                clean(cells[j + 2].get_text()), 10000 if unit == "亿" else 1
            )
    return NAMES[label], unit + kind, rows


def extract(folder, r, allowed):
    u = r["url"].replace("http://", "https://")
    if not re.fullmatch(
        r"https://www\.spb\.gov\.cn/gjyzj/(?:c\d+/)+\d{6}/[0-9a-f]{32}\.shtml", u
    ):
        raise ValueError("unexpected page URL")
    f = folder / u.split("/")[-1]
    raw = f.read_bytes()
    target, final, at, digest = json.loads(f.with_suffix(".json").read_bytes())
    if (
        target != u
        or final != u
        or sha256(raw).hexdigest() != digest
        or datetime.fromisoformat(at).tzinfo is None
    ):
        raise ValueError("article receipt mismatch")
    d = BeautifulSoup(raw.decode("utf8"), "html.parser")

    def meta(name):
        (x,) = d.select(f"meta[name={name}]")
        return x["content"]

    if meta("ArticleTitle") != r["title"]:
        raise ValueError("different dates or title")
    (stamp,) = [
        clean(s)[3:] for s in d.stripped_strings if clean(s).startswith("日期：")
    ]
    dates = [
        r["publishedTimeStr"][:10],
        stamp,
        meta("PubDate")[:10],
        meta("others").removeprefix("页面生成时间 ").strip()[:10],
    ]
    if dates[0][:7].replace("-", "") != u.split("/")[-2]:
        raise ValueError("different directory month")
    images = [
        str(date.fromisoformat(s))
        for x in d.select("img[src]")
        for s in re.findall(r"/images/[^/]*?(20\d{6})\d{6,}", x["src"])
    ]
    m = month(r["title"])
    record = {
        "title": r["title"],
        "url": u,
        "sha256": digest,
        "retrieved": at,
        "dates": dates,
        "image": max(images, default=None),
        "ready": str(max(map(date.fromisoformat, dates + images))),
        "units": {},
        "cities": {},
    }
    tables = d.select("table")[2:]
    if not tables and m == "2026-03":
        return record
    key = "handled" if m >= "2025-07" else "sent"
    for t in tables:
        name, unit, rows = table(t, allowed)
        if name in record["units"]:
            raise ValueError("duplicate measure")
        record["units"][name] = unit
        for k, bounds in rows.items():
            record["cities"].setdefault(k, {})[name] = bounds
    if set(record["units"]) != {key, "revenue"}:
        raise ValueError("different city panel")
    return record


def build(folder, allowed):
    if len(allowed) != 68 or allowed.intersection(HOLDOUT_CITIES):
        raise ValueError("incorrect city allowlist")
    pages = {}
    entries = {}
    for i in (1, 2, 3):
        file = folder / f"list{i}.json"
        raw = file.read_bytes()
        pages[file.name] = sha256(raw).hexdigest()
        for row in json.loads(raw)["data"]["results"]:
            if not row["title"].startswith("国家邮政局公布") or not row[
                "title"
            ].endswith("邮政行业运行情况"):
                continue
            m = month(row["title"])
            if "2023-01" <= m <= "2026-03":
                if m in entries:
                    raise ValueError("duplicate month")
                entries[m] = extract(folder, row, allowed)
    required = {f"{y}-{i:02}" for y in range(2023, 2026) for i in range(1, 13)} | {
        "2026-02",
        "2026-03",
    }
    if entries.keys() != required:
        raise ValueError("directory drift")
    return {"pages": pages, "months": dict(sorted(entries.items()))}


def write(folder, output, allowed):
    data = build(Path(folder), allowed)
    with Path(output).open("x", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
