"""Compare simultaneous entries of prospective buyers and sellers before signing."""

import csv
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .run_city_regime import _verified
from .run_city_resale_bjflash import verify_article

MANIFEST = "docs/analysis/six-month/CITY_RESALE_BUYERFLOW_SOURCES_20261215.csv"
MANIFEST_SHA = "d3dde9cd36ae74b9616aa47def20320c77d67c7f7ab9f85e07265942ce67da65"
ARMS = "SBDLMWFT"
READER = "scripts/analysis/run_city_resale_bjflash.py"
READER_SHA = "65aea7d22b75a459a13de57046a974fb158a3b8e3ab49d0472b56d6a58943ae8"


def interval(value):
    if not re.fullmatch(r"-?(?:0|[1-9][0-9]{0,2})(?:[.][0-9]{1,2})?", value):
        raise ValueError("invalid reported change")
    center = Decimal(value)
    if center < -100:
        raise ValueError("invalid decline")
    offset = Decimal(5).scaleb(center.as_tuple().exponent - 1)
    return center - offset, center + offset


def issue(row):
    pub = date.fromisoformat(row["published"])
    t = pub.replace(day=12)
    if pub >= t:
        t = add_months(t, 1)
    m = date.fromisoformat(row["month"] + "-01")
    start = t.replace(day=1)
    if (
        row["period"] not in ("W", "M", "P")
        or not add_months(start, -2) <= m <= pub.replace(day=1)
        or (m == start and row["period"] != "W")
        or (row["period"] == "M" and m == pub.replace(day=1))
    ):
        raise ValueError("unmatched news window")
    return str(t)


def records(cache: Path | None = None):
    _verified(ROOT / READER, READER_SHA)
    raw = _verified(ROOT / MANIFEST, MANIFEST_SHA)
    rows = list(csv.DictReader(raw.decode().splitlines(), strict=True))
    if len(rows) != 29 or len({r["id"] for r in rows}) != 29:
        raise ValueError("changed buyer-flow manifest")
    groups = defaultdict(list)
    for r in rows:
        t = issue(r)
        stamp = date.fromisoformat(r["published"]).strftime("%Y/%m-%d/")
        if (
            not re.fullmatch("[0-9]{7,8}", r["id"])
            or not re.fullmatch(
                r"https://www[.]chinanews[.]com[.]cn/[a-z]+/"
                + stamp
                + r["id"]
                + r"[.]shtml",
                r["url"],
            )
            or not re.fullmatch("[0-9a-f]{64}", r["sha256"])
            or any(not r[k] for k in ("buyer_anchor", "listing_anchor"))
        ):
            raise ValueError("invalid buyer-flow source")
        anchors = r["buyer_anchor"] + r["listing_anchor"]
        for key in ("buyers_pct", "listings_pct"):
            value = r[key]
            interval(value)
            if not re.search(
                r"(?<![0-9.])" + re.escape(value.lstrip("-")) + "%", anchors
            ):
                raise ValueError("missing printed rate")
        if cache is not None:
            code = "4-8-" + r["id"]
            article = _verified(cache / (code + ".article"), r["sha256"])
            verify_article(
                {
                    "published": r["published"],
                    "volume_anchor": r["buyer_anchor"],
                    "price_anchor": r["listing_anchor"],
                    "units": "",
                    "cache_id": code,
                },
                article,
            )
        groups[t].append(r)
    return groups


def votes(rows, t):
    def agree(values):
        sides = set(values)
        return next(iter(sides)) if len(sides) == 1 else 0

    def side(lo, hi):
        return int(lo > 0) - int(hi < 0)

    items = []
    cutoff = str(add_months(date.fromisoformat(t), -1))[:7]
    for r in rows:
        lo, hi = interval(r["buyers_pct"])
        a, b = interval(r["listings_pct"])
        buyer = side(lo, hi)
        gap = side(lo - b, hi - a)
        items.append(
            {"B": buyer, "L": -side(a, b), "D": gap, "S": buyer if buyer == gap else 0}
        )
    result = {k: agree(v[k] for v in items) for k in "SBDL"}
    for kind in ("W", "M", "F"):
        result[kind] = agree(
            v["S"]
            for r, v in zip(rows, items, strict=True)
            if (r["month"] >= cutoff if kind == "F" else r["period"] == kind)
        )
    return {**result, "T": result["S"]}


def replay(rows, groups):
    seq = []
    for w in rows:
        t = w["origin"]
        reports = groups.get(t, [])
        if reports and (w["issued_on"] < t or any(issue(r) != t for r in reports)):
            raise ValueError("not the first eligible issue")
        signals = votes(reports, t)
        cells = {}
        for city, c in w["cities"].items():
            f = c["forecast_pct"]
            calls = dict.fromkeys(ARMS, f["K"])
            if city == "北京":
                for a, d in signals.items():
                    if d * c["forecast_sign"]["K"] < 0:
                        calls[a] = f["K"] / (2 if a == "T" else -2)
            cells[city] = project(c, {**f, **calls})
        seq.append(
            {
                **w,
                "cities": cells,
                "votes": signals,
                "reports": [r["id"] for r in reports],
            }
        )
    return seq
