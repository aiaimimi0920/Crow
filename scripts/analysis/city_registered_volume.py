"""Source-specific dates and interval arithmetic for local resale activity."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .run_city_contract_check import BEIJING, BJ_SHA, SHENZHEN, SZ_SHA
from .run_city_contract_transfer import EARLY, EARLY_SHA, SUPPLEMENT, SUPPLEMENT_SHA
from .run_city_regime import _verified

CSV = ROOT / "docs/analysis/six-month/CITY_REGISTERED_GZ_SOURCES_20261213.csv"
FILES = {
    CSV: "f80b9f435d38d5b48ceb9ef8a8311b1b41e1669d6cab89be199183ff0612367f",
    BEIJING: BJ_SHA,
    SHENZHEN: SZ_SHA,
    EARLY: EARLY_SHA,
    SUPPLEMENT: SUPPLEMENT_SHA,
}
DISTRICTS = (
    "越秀",
    "海珠",
    "荔湾",
    "天河",
    "白云",
    "黄埔",
    "花都",
    "番禺",
    "南沙",
    "从化",
    "增城",
)
CITIES = ("广州", "北京", "深圳")


@dataclass(frozen=True)
class Record:
    start: date
    end: date
    public: date
    units: int
    sections: tuple[int, ...] = ()
    indexed: bool = False

    def __post_init__(self) -> None:
        if self.start > self.end or self.end > self.public or self.units <= 0:
            raise ValueError("invalid publication clock or units")
        if self.sections and (
            len(self.sections) != 11
            or sum(self.sections) != self.units
            or min(self.sections) < 0
        ):
            raise ValueError("district total mismatch")


History = dict[date, list[Record]]
Band = tuple[int, int, int]


def read(path: Path) -> list[dict]:
    return list(csv.DictReader(_verified(path, FILES[path]).decode().splitlines()))


def guangzhou(rows: list[dict]) -> History:
    result: History = {}
    first = date(2021, 1, 1)
    if len(rows) != 63:
        raise ValueError("incomplete Guangzhou calendar")
    running = 0
    for i, r in enumerate(rows):
        m = add_months(first, i)
        if r["month"] != m.isoformat()[:7]:
            raise ValueError("wrong month")
        record = Record(
            date.fromisoformat(r["start"]),
            date.fromisoformat(r["end"]),
            date.fromisoformat(r["public_by_day"]),
            int(r["units"]),
            tuple(int(r[k]) for k in DISTRICTS),
        )
        running = record.units + (running if m.month != 1 else 0)
        if running != int(r["ytd"]):
            raise ValueError("inconsistent cumulative units")
        result[m] = [record]
    return result


def sources() -> dict[str, History]:
    data: dict[str, History] = {"广州": guangzhou(read(CSV)), "北京": {}, "深圳": {}}
    bj = read(BEIJING) + [r for r in read(SUPPLEMENT) if r["attribution"] == "signed"]
    sz = read(EARLY) + read(SHENZHEN)
    for k, records in (("北京", bj), ("深圳", sz)):
        for r in records:
            m = date.fromisoformat(r["observation_month"] + "-01")
            if k == "深圳" and r["verification"] not in ("indexed", "direct"):
                raise ValueError("unknown verification")
            q = Record(
                m,
                add_months(m, 1) - timedelta(days=1),
                date.fromisoformat(r["public_by_day"]),
                int(r["units"]),
                indexed=r.get("verification") == "indexed",
            )
            data[k].setdefault(m, []).append(q)
    return data


def compare(before: list[Band], after: list[Band]) -> int:
    a, b, d = map(sum, zip(*before, strict=True))
    x, y, e = map(sum, zip(*after, strict=True))
    return int(x * d > b * e) - int(y * d < a * e)


def trend(bands: list[Band]) -> dict:
    if len(bands) != 6:
        raise ValueError("need six observations")
    a, b = bands[:3], bands[3:]
    net = compare(a, b)
    pairs = [compare([x], [y]) for x, y in zip(a, b, strict=True)]
    steady = net if net and pairs[-1] == net and pairs.count(net) >= 2 else 0
    robust = (
        steady
        if steady
        and all(
            compare(a[:i] + a[i + 1 :], b[:i] + b[i + 1 :]) == steady for i in range(3)
        )
        else 0
    )
    return {
        "net": net,
        "pairs": pairs,
        "steady": steady,
        "robust": robust,
        "last": compare([b[1]], [b[2]]),
    }


def snapshot(data: History, at: date, indexed: bool = False) -> dict:
    first = at.replace(day=1)

    def visible(m: date) -> list[Record]:
        return [
            r for r in data.get(m, ()) if r.public < at and (indexed or not r.indexed)
        ]

    lag = 1 if visible(add_months(first, -1)) else 2
    months = [add_months(first, i - lag) for i in range(-5, 1)]
    history = [visible(m) for m in months]
    meta = {"lag": lag, "end_month": months[-1].isoformat()[:7]}
    if not history[-1]:
        return {**meta, "status": "stale"}
    if not all(history):
        return {**meta, "status": "gap"}
    choices = []
    periods = set()
    for m, rs in zip(months, history, strict=True):
        bounds = {(r.start, r.end) for r in rs}
        if len(bounds) != 1:
            raise ValueError("incompatible observation periods")
        start, end = bounds.pop()
        if start == m and end == add_months(m, 1) - timedelta(days=1):
            periods.add("calendar")
        elif start == add_months(m, -1).replace(day=26) and end == m.replace(day=25):
            periods.add("cut25")
        else:
            return {**meta, "status": "invalid_period"}
        values = [r.units for r in rs]
        choices.append((min(values), max(values), (end - start).days + 1))
    if len(periods) != 1:
        return {**meta, "status": "mixed"}
    stats = trend(choices)
    sections = []
    if history[-1][0].sections:
        if any(len(rs) != 1 or not rs[0].sections for rs in history):
            raise ValueError("missing districts")
        for i in range(11):
            sections.append(
                trend(
                    [
                        (rs[0].sections[i], rs[0].sections[i], q[2])
                        for rs, q in zip(history, choices, strict=True)
                    ]
                )["steady"]
            )
    return {
        **meta,
        "status": "ok",
        "period": periods.pop(),
        "bounds": choices,
        "published": str(max(r.public for rs in history for r in rs)),
        **stats,
        "districts": sections,
    }
