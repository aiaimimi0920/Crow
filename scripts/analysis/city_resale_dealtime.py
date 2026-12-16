"""Disentangle buyer decision time from listing-to-contract time in Beijing."""

import csv
import re
from collections import defaultdict
from datetime import date, datetime, timedelta

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_resale_askturn import origin
from .run_city_regime import _verified

FILE = "docs/analysis/six-month/CITY_RESALE_DEALTIME_SOURCES_20261216.csv"
DIGEST = "eb2a8afcb96d451188dcc715226a214dd61d47cac890b208720a8ae11a9de4fa"
TYPES = {"monthly", "quarter", "mixed", "prior", "rolling", "trend"}


def validate(r):
    day = date.fromisoformat(r["published"])
    t = origin(day)
    m = date.fromisoformat(r["month"] + "-01")
    received = datetime.fromisoformat(r["received"])
    if (
        received.utcoffset() != timedelta(hours=8)
        or received.date() <= day
        or not add_months(t.replace(day=1), -2) <= m <= day.replace(day=1)
        or r["comparison"] not in TYPES
        or r["buyer"] not in {"0", "1", "-1"}
        or r["seller"] not in {"0", "1", "-1"}
        or r["buyer"] == r["seller"] == "0"
        or not re.fullmatch(r"[0-9]{7,8}", r["id"])
        or not re.fullmatch(
            r"https://www[.]chinanews[.]com[.]cn/[a-z]+/"
            + day.strftime("%Y/%m-%d/")
            + r["id"]
            + r"[.]shtml",
            r["url"],
        )
        or not re.fullmatch("[0-9a-f]{64}", r["sha256"])
        or "成交周期" not in r["anchor"]
        or not re.search(r"[0-9]天", r["anchor"])
        or ("环比" in r["anchor"]) != (r["comparison"] == "monthly")
    ):
        raise ValueError("invalid duration evidence")
    return str(t)


def verify(cache, r):
    from bs4 import BeautifulSoup

    raw = _verified(cache / (r["id"] + ".shtml"), r["sha256"])
    encoding = "utf-8" if b"utf-8" in raw[:500].lower() else "gb18030"
    soup = BeautifulSoup(raw.decode(encoding, errors="replace"), "html.parser")
    (body,) = soup.select(".left_zw")
    (clock,) = soup.select(".left-time,.content_left_time,.left_time")
    phrase = "".join(body.get_text().split())
    stamp = date.fromisoformat(r["published"]).strftime("%Y年%m月%d日")
    if (
        stamp not in clock.get_text()
        or "北京" not in phrase
        or r["anchor"] not in phrase
        or chr(65533) in phrase
    ):
        raise ValueError("unmatched duration article")


def votes(rows, t):
    recent = str(add_months(date.fromisoformat(t), -1))[:7]
    main = [r for r in rows if r["comparison"] == "monthly" and r["month"] == recent]

    def side(items, keys):
        xs = {int(r[k]) for r in items for k in keys if r[k] != "0"}
        return xs.pop() if len(xs) == 1 else 0

    both = ("buyer", "seller")
    broad = side(main, both)
    paired = broad if any(r["buyer"] == r["seller"] != "0" for r in main) else 0
    return [paired, broad, side(rows, ["buyer"]), side(rows, ["seller"])]


def book(cache=None):
    rows = list(
        csv.DictReader(
            _verified(ROOT / FILE, DIGEST).decode().splitlines(), strict=True
        )
    )
    groups = defaultdict(list)
    if len(rows) != 10 or len({r["id"] for r in rows}) != 10:
        raise ValueError("unexpected article set")
    for r in rows:
        t = validate(r)
        if cache is not None:
            verify(cache, r)
        groups[t].append(r)
    return {t: votes(rs, t) for t, rs in groups.items()}, min(
        r["received"] for r in rows
    )
