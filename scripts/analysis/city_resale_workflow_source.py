"""Read actual holiday/shift notices and the separate live-only Wenzhou table."""

import argparse
import json
import re
from datetime import date, datetime, timedelta
from hashlib import sha256
from pathlib import Path

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT, safe_output

from .city_resale_wenzhou import ZONE, verify

SOURCE = ROOT / "docs/analysis/six-month/CITY_RESALE_WORKFLOW_SOURCES_20261215.json"
YEARS = range(2021, 2027)


def shifts(year, lines):
    off: set[date] = set()
    work: set[date] = set()
    for line in lines:
        plain = re.sub("（[^）]*）", "", line)
        first = plain.split("。")[0].split("：")[1].split("放假")[0]
        days: list[date] = []
        for token in first.split("至"):
            match = re.fullmatch(r"(?:(\d{4})年)?(?:(\d+)月)?(\d+)日", token)
            if not match:
                raise ValueError("unexpected leave range")
            y, m, d = match.groups()
            days.append(date(int(y or year), int(m) if m else days[0].month, int(d)))
        length = (days[-1] - days[0]).days + 1
        total = re.search(r"共(\d+)天", plain)
        if not 1 <= length <= 10 or (total and length != int(total[1])):
            raise ValueError("holiday length mismatch")
        off.update(days[0] + timedelta(days=i) for i in range(length))
        if "上班" in plain:
            extra = plain.split("上班")[0].split("。")[-1]
            for item in extra.split("、"):
                extra_day = re.fullmatch(r"(\d+)月(\d+)日", item)
                if not extra_day:
                    raise ValueError("unexpected make-up day")
                day = date(year, int(extra_day[1]), int(extra_day[2]))
                if day.weekday() < 5 or day in work:
                    raise ValueError("invalid make-up weekend")
                work.add(day)
    if off & work or any(d.year != year and d.weekday() < 5 for d in off):
        raise ValueError("overlapping or cross-year adjustment")
    return sorted(str(d) for d in off if d.year == year), sorted(map(str, work))


def notice(year, raw):
    html = raw["html"]
    h = BeautifulSoup(html, "html.parser")
    if (
        sha256(html.encode()).hexdigest() != raw["sha256"]
        or not raw["url"].startswith("https://www.gov.cn/zhengce/content/")
        or f"国务院办公厅关于{year}年部分节假日安排的通知" not in h.title.get_text()
    ):
        raise ValueError("mismatched calendar notice")
    stamp = datetime.fromisoformat(raw["retrieved"])
    day = max(
        date.fromisoformat(h.select_one(f'meta[name="{k}"]')["content"][:10])
        for k in ("firstpublishedtime", "lastmodifiedtime")
    )
    if (
        stamp.utcoffset() != ZONE.utcoffset(None)
        or stamp > datetime.now(ZONE)
        or day > stamp.date()
        or day.year != year - 1
    ):
        raise ValueError("unexpected notice clock")
    lines = [
        s
        for p in h.select("p")
        if re.match("[一二三四五六七]、", s := p.get_text(strip=True))
    ]
    if len(lines) not in (6, 7) or not all(
        k in "".join(lines)
        for k in ("元旦", "春节", "清明", "劳动", "端午", "中秋", "国庆")
    ):
        raise ValueError("missing holiday")
    off, work = shifts(year, lines)
    return {
        **{k: raw[k] for k in ("url", "retrieved", "sha256")},
        "public": str(day),
        "notice": lines,
        "leave": off,
        "makeup": work,
    }


def calendar(reports):
    days = {}
    for year in YEARS:
        r = reports[str(year)]
        off, work = shifts(year, r["notice"])
        if (off, work) != (r["leave"], r["makeup"]):
            raise ValueError("calendar reconstruction mismatch")
        day = date(year, 1, 1)
        while day.year == year:
            days[day] = str(day) in work or (day.weekday() < 5 and str(day) not in off)
            day += timedelta(days=1)
    return days


def build(copies):
    def read(key):
        return json.loads((copies / f"{key}.json").read_bytes())

    official = {str(y): notice(y, read(y)) for y in YEARS}
    calendar(official)
    return {"notices": official, "wenzhou": verify(read(0))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--copies", type=Path, required=True)
    parser.add_argument("--create", action="store_true")
    parser.add_argument("--archive")
    args = parser.parse_args()
    obj = build(args.copies)
    data = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()
    if args.create:
        with SOURCE.open("xb") as stream:
            stream.write(data)
    if SOURCE.read_bytes() != data:
        raise ValueError("changed snapshot")
    if args.archive:
        root = safe_output(args.archive)
        root.mkdir()
        for key in (0, *YEARS):
            with (root / f"{key}.json").open("xb") as out:
                out.write((args.copies / f"{key}.json").read_bytes())
        if build(root) != obj:
            raise ValueError("different evidence after archive")
    print(sha256(data).hexdigest())
