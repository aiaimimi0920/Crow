"""Validate the two CNI calendars and select closes strictly before issue day."""

from __future__ import annotations

import json
from bisect import bisect_left
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from src.analysis.six_month.contracts import add_months

from .city_direction import _local_day
from .run_city_regime import _verified

INDEX_SHA = "330597b1e0fa5b3c63bbc795aa619651db017a318bb6a7649fd2c4e243360ba5"
CODES = {"399393": "国证地产", "399317": "国证A指"}
COLUMNS = [
    "timestamp",
    "current",
    "high",
    "open",
    "low",
    "close",
    "chg",
    "percent",
    "amount",
    "volume",
    "avg",
]
LAUNCH = date(2012, 8, 20)
END = date(2026, 4, 30)
CONFLICT = date(2016, 11, 30)
Closes = dict[date, Decimal]
Pair = tuple[Decimal, Decimal]


def read(raw: bytes, code: str, freq: str) -> Closes:
    data = json.loads(raw, parse_float=Decimal, parse_int=Decimal)
    series = data["data"]
    rows = series["data"]
    if (
        data["code"] != 200
        or series["indexCode"] != code
        or series["indexName"] != CODES[code]
        or series["item"] != COLUMNS
        or not rows
        or data["total"] != len(rows)
        or freq not in ("day", "month")
    ):
        raise ValueError("unexpected CNI series")
    values: Closes = {}
    previous = None
    for row in reversed(rows):
        if len(row) != len(COLUMNS):
            raise ValueError("unexpected CNI row")
        day = date.fromisoformat(row[0])
        close = row[5]
        if (
            not isinstance(close, Decimal)
            or not close.is_finite()
            or close <= 0
            or (previous is not None and day <= previous)
        ):
            raise ValueError("invalid close or calendar order")
        if freq == "day":
            if day.weekday() > 4 or not row[4] <= close <= row[2] or row[1] != close:
                raise ValueError("inconsistent daily quote")
            if previous is not None and abs(
                close - values[previous] - row[6]
            ) > Decimal("0.001"):
                raise ValueError("daily change mismatch")
        values[day] = close
        previous = day
    return values


def reconcile(daily: Closes, monthly: Closes) -> Closes:
    ends = {d.replace(day=1): d for d in sorted(daily)}
    if len(ends) != len(monthly):
        raise ValueError("missing month end")
    matched = {}
    for (month, day), stamp in zip(ends.items(), sorted(monthly), strict=True):
        if month != stamp.replace(day=1) or (
            stamp != day and (day, stamp) != (date(2020, 1, 23), date(2020, 1, 31))
        ):
            raise ValueError("unexpected month stamp")
        if monthly[stamp] != daily[day] and day != CONFLICT:
            raise ValueError("unexpected month close")
        matched[day] = monthly[stamp]
    return matched


def relative(start: Pair, stop: Pair) -> int:
    difference = stop[0] * start[1] - stop[1] * start[0]
    return (difference > 0) - (difference < 0)


@dataclass(frozen=True)
class Quotes:
    dates: tuple[date, ...]
    daily: dict[date, Pair]
    monthly: dict[date, Pair]
    taken: date

    def signal(self, last: str, issued: str, *, actual: bool) -> dict | None:
        at = date.fromisoformat(issued)
        boundary = add_months(date.fromisoformat(last + "-01"), 1)
        if boundary >= at or at > self.dates[-1]:
            raise ValueError("invalid issue or insufficient quotes")
        if boundary <= LAUNCH or (actual and self.taken >= at):
            return None
        i = bisect_left(self.dates, boundary)
        j = bisect_left(self.dates, at)
        if not i or i >= j:
            raise ValueError("missing bridge closes")
        start, stop = self.dates[i - 1], self.dates[j - 1]
        if str(start)[:7] != last:
            raise ValueError("missing anchor month")
        side = relative(self.daily[start], self.daily[stop])
        if side != relative(self.monthly[start], self.daily[stop]):
            raise ValueError("direction depends on conflicting close")
        return {
            "anchor": str(start),
            "stop": str(stop),
            "side": side,
            "sessions": j - i,
            "different_anchor": self.daily[start] != self.monthly[start],
        }


def load(folder: Path) -> tuple[Quotes, dict]:
    index = json.loads(_verified(folder / "index.json", INDEX_SHA))

    def series(code: str, freq: str) -> Closes:
        name = f"{code}-{freq}.json"
        return read(_verified(folder / name, index[name]["sha256"]), code, freq)

    panels = {}
    for code in CODES:
        days = series(code, "day")
        ends = reconcile(days, series(code, "month"))
        if (
            len(days) != 3325
            or len(ends) != 165
            or min(days) != LAUNCH
            or max(days) != END
            or {d for d, v in ends.items() if days[d] != v} != {CONFLICT}
        ):
            raise ValueError("unexpected quote coverage")
        panels[code] = (days, ends)
    (a, b), (c, d) = panels.values()
    if a.keys() != c.keys() or b.keys() != d.keys():
        raise ValueError("unpaired CNI dates")
    taken = max(_local_day(v["taken_at"]) for v in index.values())
    daily = {day: (a[day], c[day]) for day in a}
    monthly = {day: (b[day], d[day]) for day in b}
    return Quotes(tuple(sorted(a)), daily, monthly, taken), index
