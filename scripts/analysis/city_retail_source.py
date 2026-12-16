"""Reproduce the category-level snapshot from a local archive of official releases."""

import argparse
import csv
import json
import re
from datetime import date, datetime, timedelta
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.city_reference import Tables
from src.analysis.six_month.contracts import add_months

from .city_sales_source import source, tenths, unique

COLUMNS = (
    "period",
    "released",
    "url_day",
    "retrieved_at",
    "url",
    "sha256",
    "T",
    "G",
    "F",
    "D",
    "A",
)
LABELS = {
    "T": ("社会消费品零售总额",),
    "G": ("其中：限额以上单位商品零售", "其中：限额以上单位商品零售额"),
    "F": ("家具类",),
    "D": ("建筑及装潢材料类",),
    "A": ("家用电器和音像器材类",),
}
PERIODS = [
    date(y, m, 1)
    for y in range(2021, 2027)
    for m in range(2, 13)
    if (2021, 12) <= (y, m) <= (2026, 10)
]


def table_values(rows, month):
    first = "1—2月" if month == 2 else f"{month}月"
    periods = [first] if month == 2 else [first, f"1—{month}月"]
    header = ["绝对量（亿元）", "同比增长（%）"] * len(periods)
    valid = [header]
    if month == 12:
        valid.append([*header[:-1], "比上年增长（%）"])
    if len(rows) < 2 or rows[0] != ["指标", *periods] or rows[1] not in valid:
        raise ValueError("unexpected monthly or YTD layout")
    pos = {
        k: unique([i for i, r in enumerate(rows) if r and r[0] in labels], k)
        for k, labels in LABELS.items()
    }
    if not pos["T"] < pos["G"] < min(pos[k] for k in "FDA"):
        raise ValueError("category outside above-threshold retail")
    out = {}
    for k, i in pos.items():
        r = rows[i]
        if len(r) != 1 + 2 * len(periods) or not re.fullmatch("[0-9]+", r[1]):
            raise ValueError("incorrect monthly columns")
        out[k] = tenths(r[2])
        if out[k] < -1000:
            raise ValueError("impossible nominal growth")
    return out


def extract(raw, meta):
    url = meta["url"]
    if source(url) != "nbs" or sha256(raw).hexdigest() != meta["sha256"]:
        raise ValueError("invalid page provenance")
    stamp = date.fromisoformat(Path(url).name[1:9])
    taken = datetime.fromisoformat(meta["taken_at"])
    doc = Tables()
    doc.feed(raw.decode("utf-8-sig"))
    doc.close()
    day = date.fromisoformat(
        unique(
            re.findall(r"(20\d\d/\d\d/\d\d)\d\d:\d\d", doc.text[:350]),
            "publication day",
        ).replace("/", "-")
    )
    t = add_months(day.replace(day=1), -1)
    if (
        t not in PERIODS
        or taken.utcoffset() != timedelta(hours=8)
        or taken.date() < max(day, stamp)
    ):
        raise ValueError("invalid period or retrieval clock")
    subjects = [f"{t.month}月", f"{t.month}月份", f"1—{t.month}月份"]
    if t.month in (3, 6, 12):
        subjects.append({3: "一季度", 6: "上半年", 12: ""}[t.month])
    if not any(
        doc.text.startswith(f"{t.year}年{x}社会消费品零售总额") for x in subjects
    ):
        raise ValueError("unexpected report subject")
    period = "1—2" if t.month == 2 else str(t.month)
    copies = []
    for before, rows in doc.tables:
        if not any(r and r[0] == "社会消费品零售总额" for r in rows):
            continue
        if not re.search(
            rf"{t.year}年{period}月份(?:及上半年)?社会消费品零售总额主要数据$", before
        ):
            raise ValueError("unexpected observation month")
        copies.append(table_values(rows, t.month))
    return dict(
        period=str(t)[:7],
        released=str(day),
        url_day=str(stamp),
        retrieved_at=taken.isoformat(),
        url=url,
        sha256=meta["sha256"],
        **unique(copies, "retail tables"),
    )


def snapshot(cache):
    rows = []
    for p in cache.glob("cn-t*.html"):
        retry = p.with_name("retry-" + p.name)
        if retry.exists():
            p = retry
        meta = json.loads(p.with_suffix(".json").read_bytes())
        if p.name.removeprefix("retry-") != "cn-" + Path(meta["url"]).name:
            raise ValueError("wrong source filename")
        rows.append(extract(p.read_bytes(), meta))
    rows.sort(key=lambda v: v["period"])
    if [v["period"] for v in rows] != [str(t)[:7] for t in PERIODS]:
        raise ValueError("incomplete retail series")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    data = snapshot(args.cache)
    from src.analysis.six_month.__main__ import safe_output

    with safe_output(args.output).open("x", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(data)
