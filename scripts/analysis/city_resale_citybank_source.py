"""Validate raw, unadjusted daily sessions against monthly bars and a separate calendar."""

import json
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from .city_resale_localbond_source import BASE, LAST, read

FACTS = "docs/analysis/six-month/CITY_RESALE_CITYBANK_SOURCES_20261216.json"
HOST = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param="
CITIES = {
    "北京": ("601169", 2011),
    "南京": ("601009", 2011),
    "宁波": ("002142", 2011),
    "贵阳": ("601997", 2015),
    "杭州": ("600926", 2015),
    "成都": ("601838", 2017),
    "长沙": ("601577", 2017),
    "郑州": ("002936", 2017),
    "青岛": ("002948", 2019),
    "西安": ("600928", 2019),
    "厦门": ("601187", 2019),
    "重庆": ("601963", 2021),
    "兰州": ("001227", 2021),
}
LARGE = {
    k: (c, 2011)
    for k, c in zip(
        ("工商", "建设", "农业", "中国"),
        ("601398", "601939", "601288", "601988"),
        strict=True,
    )
}


def page(root, name, url):
    body, meta = read(root, name + ".json", name + ".meta.json", url)
    return json.loads(body), meta


def calendar(root):
    url = (
        BASE
        + "?indexCode=399317&startDate=2011-01-01&endDate="
        + LAST
        + "&frequency=day"
    )
    obj, meta = page(root, "calendar", url)
    data = obj["data"]
    if data["indexCode"] != "399317" or data["item"][0] != "timestamp":
        raise ValueError("unexpected market")
    days = [date.fromisoformat(d[0]).isoformat() for d in reversed(data["data"])]
    if (
        days != sorted(set(days))
        or len(days) != obj["total"]
        or len(days) != 3721
        or days[0] != "2011-01-04"
        or days[-1] != LAST
    ):
        raise ValueError("invalid market sessions")
    return days, meta


def price(value):
    x = Decimal(value) * 100
    if not x.is_finite() or not 0 < x < 100000 or int(x) != x:
        raise ValueError("invalid quote in cents")
    return int(x)


def bars(obj, sym, name, freq, start, end):
    data = obj["data"][sym]
    if obj["code"] != 0 or data["qt"][sym][1:3] != [name + "银行", sym[2:]]:
        raise ValueError("unmatched security")
    out = {}
    for row in data[freq]:
        d = date.fromisoformat(row[0]).isoformat()
        o, c, h, l = map(price, row[1:5])
        if (
            d in out
            or not start <= d <= end
            or not l <= min(o, c) <= max(o, c) <= h
            or not Decimal(row[5]) > 0
        ):
            raise ValueError("invalid unadjusted bar")
        out[d] = [o, c]
    if not out or list(out) != sorted(out) or len(out) >= 640:
        raise ValueError("incomplete or unordered bars")
    return out


def series(root, name, code, year, sessions):
    sym = ("sh" if code.startswith("6") else "sz") + code
    pages = {}

    def fetch(freq, key, start, end):
        url = f"{HOST}{sym},{freq},{start},{end},640,"
        data, pages[key] = page(root, code + "-" + key, url)
        return bars(data, sym, name, freq, start, end)

    days = {}
    for y in range(year, 2026, 2):
        days.update(
            fetch("day", str(y), str(y) + "-01-01", min(str(y + 1) + "-12-31", LAST))
        )
    if not days.keys() <= sessions or max(days) != LAST:
        raise ValueError("not a market session")
    months = fetch("month", "month", "2011-01-01", LAST)
    starts = {}
    ends = {}
    for d, (o, c) in days.items():
        starts.setdefault(d[:7], o)
        ends[d[:7]] = [d, c]
    if {d: [starts[m], c] for m, (d, c) in ends.items()} != months:
        raise ValueError("month reconciliation failed")
    return {"code": code, "raw": pages, "months": len(months), "cents": days}


def prepare(root):
    calendar_days, meta = calendar(root)
    sessions = set(calendar_days)
    banks = {
        k: series(root, k, c, y, sessions) for k, (c, y) in (CITIES | LARGE).items()
    }
    return {"calendar": meta, "days": calendar_days, "banks": banks}


if __name__ == "__main__":
    import sys

    from src.analysis.six_month.__main__ import ROOT

    payload = prepare(Path(sys.argv[1]))
    frozen = (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    ).encode()
    with (ROOT / FACTS).open("xb") as f:
        f.write(frozen)
    print(sha256(frozen).hexdigest())
