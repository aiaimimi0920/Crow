"""Read the current-month survey rates, never the year-to-date averages."""

import argparse
import csv
import json
import re
from datetime import date, datetime, timedelta
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.city_reference import Tables
from src.analysis.six_month.contracts import add_months

PERIODS = [
    f"{y}-{m:02d}"
    for y in range(2022, 2027)
    for m in range(2, 13)
    if (2022, 5) <= (y, m) <= (2026, 3)
]
FIELDS = (
    "period",
    "published",
    "stamped",
    "retrieved",
    "url",
    "sha256",
    "N",
    "L",
    "H",
    "M",
)
URL = re.compile(r"https://www\.stats\.gov\.cn/sj/zxfb/(\d{6})/t(\d{8})_\d+\.html")


def value(text, prefix):
    matches = re.findall(prefix + r"(\d\.\d)%", text)
    if len(matches) != 2 or matches[0] != matches[1]:
        raise ValueError("missing or inconsistent survey duplicates: " + prefix)
    return matches[0]


def rates(text, period):
    m = int(period[-2:])
    lead = rf"(?<!\d){m}月份，全国城镇调查失业率为"
    if period == "2022-06":
        lead = r"4月份，全国城镇调查失业率为6\.1%；5、6月份连续回落，分别为5\.9%、"
    return {
        "N": value(text, lead),
        "L": value(text, "31个大城市城镇调查失业率为"),
        "H": value(text, "本地户籍(?:人口|劳动力)调查失业率为"),
        "M": value(text, "外来户籍(?:人口|劳动力)调查失业率为"),
    }


def check_columns(tables, period, values):
    count = 0
    for _, tab in tables:
        rows = [r for r in tab if r and "调查失业率" in r[0]]
        if not rows:
            continue
        if (
            tab[0][:2] != ["指标", str(int(period[-2:])) + "月"]
            or len(rows) != 2
            or not re.fullmatch("[七九]、全国城镇调查失业率（%）", rows[0][0])
            or rows[1][0] != "31个大城市城镇调查失业率"
            or any(
                len(r) < 2 or r[1] != values[k] for r, k in zip(rows, "NL", strict=True)
            )
        ):
            raise ValueError("monthly columns disagree")
        count += 1
    if count != (2 if period >= "2024-02" else 0):
        raise ValueError("unexpected survey table count")


def extract(raw, meta):
    match = URL.fullmatch(meta["url"])
    if (
        not match
        or match[1] != match[2][:6]
        or sha256(raw).hexdigest() != meta["sha256"]
    ):
        raise ValueError("invalid release provenance")
    stamp = date.fromisoformat(match[2])
    seen = datetime.fromisoformat(meta["taken_at"])
    doc = Tables()
    doc.feed(raw.decode("utf-8-sig"))
    doc.close()
    dates = re.findall(r"(20\d\d/\d\d/\d\d)\d\d:\d\d", doc.text[:300])
    if len(dates) != 1:
        raise ValueError("ambiguous release day")
    day = date.fromisoformat(dates[0].replace("/", "-"))
    period = str(add_months(day.replace(day=1), -1))[:7]
    if (
        period not in PERIODS
        or seen.utcoffset() != timedelta(hours=8)
        or max(day, stamp) > seen.date()
        or "经济" not in doc.text[:50]
    ):
        raise ValueError("invalid report or retrieval clock")
    vals = rates(doc.text, period)
    check_columns(doc.tables, period, vals)
    return dict(
        period=period,
        published=str(day),
        stamped=str(stamp),
        retrieved=seen.isoformat(),
        url=meta["url"],
        sha256=meta["sha256"],
        **{k: int(v.replace(".", "")) for k, v in vals.items()},
    )


def snapshot(cache):
    rows = []
    for file in cache.glob("t*.html"):
        meta = json.loads(file.with_suffix(".json").read_bytes())
        if Path(meta["url"]).name != file.name:
            raise ValueError("wrong release file")
        rows.append(extract(file.read_bytes(), meta))
    rows.sort(key=lambda r: r["period"])
    if [r["period"] for r in rows] != PERIODS:
        raise ValueError("incomplete or duplicated monthly series")
    return rows


if __name__ == "__main__":
    from src.analysis.six_month.__main__ import safe_output

    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    batch = snapshot(args.cache)
    with safe_output(args.output).open("x", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(batch)
