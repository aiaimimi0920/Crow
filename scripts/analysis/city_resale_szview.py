"""Check the Shenzhen source and isolate its impact on the locked viewing study."""

import csv
import re
from datetime import date, datetime, timedelta

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_paired_study import summarize
from .city_resale_modelclash import stress
from .city_resale_visitage import PAIRS, timing
from .run_city_regime import _verified

CITY = "深圳"
SOURCE = "docs/analysis/six-month/CITY_RESALE_SZVIEW_SOURCES_20261215.csv"
DIGEST = "e3676657571a3dfc3bcd055a43137f75b36a4d8e24b0007bf3b5efaa61b81c45"


def validate(r):
    stamp = datetime.strptime(r["updated"] + "+0800", "%Y-%m-%d %H:%M%z")
    acquired = datetime.fromisoformat(r["acquired"])
    if (
        r["city"] != CITY
        or acquired.utcoffset() != timedelta(hours=8)
        or stamp.date().isoformat() != r["published"]
        or stamp.date() >= acquired.date()
        or not re.fullmatch("[0-9]{5}", r["id"])
        or not re.fullmatch("[0-9a-f]{64}", r["sha256"])
        or not re.fullmatch(
            r"https://(shenzhen|www)[.]leyoujia[.]com/zx/detail/"
            + r["id"]
            + r"[.]html",
            r["url"],
        )
    ):
        raise ValueError("invalid local source identity or clock")
    if r["kind"] == "skip":
        if any(r[a] for a in ("month", "side", "quote")):
            raise ValueError("unexpected skipped vote")
    elif (
        r["kind"] != "M"
        or r["side"] not in ("1", "-1", "0")
        or not all(x in r["quote"] for x in ("二手", "带看", "环比"))
        or add_months(date.fromisoformat(r["month"] + "-01"), 1) > stamp.date()
    ):
        raise ValueError("invalid monthly comparison")


def verify(cache, r):
    from bs4 import BeautifulSoup

    raw = _verified(cache / ("zx-detail-" + r["id"] + ".html"), r["sha256"])
    page = BeautifulSoup(raw.decode(), "html.parser")
    (stamp,) = page.select(".articleBox .attr")
    (body,) = page.select(".articleBox .article-content")
    text = "".join(body.get_text().split())
    if (
        "更新时间：" + r["updated"] not in stamp.get_text(strip=True)
        or CITY not in text
        or r["quote"] not in text
    ):
        raise ValueError("different monthly report")


def reports(cache=None):
    rows = list(
        csv.DictReader(
            _verified(ROOT / SOURCE, DIGEST).decode().splitlines(), strict=True
        )
    )
    for r in rows:
        validate(r)
        if cache is not None:
            verify(cache, r)
    selected = [r for r in rows if r["kind"] == "M"]
    if len(rows) != 30 or len({r["id"] for r in rows}) != 30 or len(selected) != 10:
        raise ValueError("different Shenzhen sample")
    return selected, max(r["acquired"] for r in rows)


def evaluate(rows, ledger):
    stats = {
        "ledger": ledger,
        "timing": timing(ledger),
        "stress": stress(rows, "B", "F"),
    }
    for tag, batch in (("all", rows), ("recent", rows[-70:])):
        stats[tag] = summarize(batch, PAIRS)
    z = stats["all"]
    if sum(t["net"] for t in stats["timing"].values()) != z["pairs"]["B-F"]["net"]:
        raise ValueError("different Shenzhen timing")
    return stats


def city_panel(rows, ledger):
    only = [{**w, "cities": {CITY: w["cities"][CITY]}} for w in rows]
    return evaluate(only, [r for r in ledger if r["city"] == CITY])


def passes(stats):
    z = stats["all"]
    s = stats["stress"]
    return (
        all(
            stats[t]["pairs"]["B-F"]["net"] > 0
            and stats[t]["pairs"]["B-F"]["mae_delta_pp"] <= 0
            for t in ("all", "recent")
        )
        and min(s["spaced"], s["drop_two"]) > 0
        and all(s["net"] > z["pairs"][a + "-F"]["net"] for a in "PZR")
        and all(v["B-F"]["hit_delta_pp"][0] > 0 for v in z["intervals"].values())
    )
