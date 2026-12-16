"""Check the two CNI housing-chain series against the existing trading calendar."""

import json
from datetime import date, datetime
from decimal import Decimal

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_equity_source import COLUMNS
from .city_resale_banktrade_source import market
from .run_city_regime import _verified

FOLDER = OUTPUT_ROOT / "cni-housing-chain-20261215-v1"
MANIFESTS = {
    "index.json": "e9f929eef4a267f0bafc1ab635f840fa12f1608df2201eefb598807eb2919666",
    "weekly.json": "7ca6838c44fdb2deecf374e247afd3036df95c36ad30ff23574e2c231bb19a07",
}
LAUNCH = date(2015, 2, 16)
FIRST_WEEK = date(2020, 7, 10)
NAMES = {"980048": "国证建材", "980028": "龙头家电"}


def parse(raw, code, freq):
    obj = json.loads(raw, parse_float=Decimal, parse_int=Decimal)
    data = obj["data"]
    rows = data["data"]
    if (
        obj["code"] != 200
        or data["indexName"] != NAMES[code]
        or data["indexCode"] != code
        or data["item"] != COLUMNS
        or not rows
        or len(rows) != obj["total"]
    ):
        raise ValueError("unexpected CNI series")
    closes = {}
    suspect = set()
    prev = None
    for row in reversed(rows):
        if len(row) != len(COLUMNS):
            raise ValueError("wrong row width")
        d = date.fromisoformat(row[0])
        if d < LAUNCH or (prev and d <= prev):
            raise ValueError("bad session order")
        x = row[5]
        if not isinstance(x, Decimal) or not x.is_finite() or x <= 0:
            raise ValueError("invalid close")
        if not row[4] <= x <= row[2]:
            if freq != "week":
                raise ValueError("close outside range")
            suspect.add(d)
        if freq == "day":
            if d.weekday() > 4 or x != row[1]:
                raise ValueError("bad session")
            if prev:
                change = x - closes[prev]
                percent = Decimal(row[7].removesuffix("%"))
                if (
                    change != row[6]
                    or not row[7].endswith("%")
                    or abs(change * 100 / closes[prev] - percent) > Decimal("0.005")
                ):
                    raise ValueError("inconsistent daily return")
        closes[d] = x
        prev = d
    return closes, suspect


def reconcile(daily, bars, suspect, freq):
    def key(d):
        return d.isocalendar()[:2] if freq == "week" else (d.year, d.month)

    ends = {key(d): d for d in daily}
    if len({key(d) for d in bars}) != len(bars):
        raise ValueError("duplicate reporting period")
    flagged = set()
    for stamp, x in bars.items():
        d = ends.get(key(stamp))
        if d is None or daily[d] != x:
            raise ValueError("different closing price")
        if stamp in suspect:
            flagged.add(d)
    return flagged


def load(doc):
    dates, data, inputs, taken = market()
    if taken != doc["banktrade_available_at"] or any(
        doc["inputs"][k] != h for k, h in inputs.items()
    ):
        raise ValueError("different market tape")
    days = tuple(d for d in dates if d >= LAUNCH)
    if len(days) != 2721 or days[0] != LAUNCH:
        raise ValueError("unexpected calendar")
    raw = {}
    clocks = []
    for path, digest in MANIFESTS.items():
        index = json.loads(_verified(FOLDER / path, digest))
        doc["inputs"][FOLDER.name + "/" + path] = digest
        for name, meta in index.items():
            raw[name] = _verified(FOLDER / name, meta["sha256"])
            doc["inputs"][FOLDER.name + "/" + name] = meta["sha256"]
            clocks.append(datetime.fromisoformat(meta["taken_at"]))
    prices = {c: {d: data[c][d][0] for d in days} for c in ("399317", "399393")}
    suspect = set()
    coverage = {}
    for code in NAMES:
        daily, _ = parse(raw[code + "-day.json"], code, "day")
        if tuple(daily) != days:
            raise ValueError("different session dates")
        prices[code] = daily
        coverage[code] = {}
        for freq in ("week", "month"):
            bars, bad = parse(raw[f"{code}-{freq}.json"], code, freq)
            flagged = reconcile(daily, bars, bad, freq)
            suspect.update(flagged)
            coverage[code][freq] = {
                "first": str(min(bars)),
                "last": str(max(bars)),
                "matched": len(bars),
                "bad_range_sessions": sorted(map(str, flagged)),
            }
            if code == "980048" and freq == "week" and min(bars) != FIRST_WEEK:
                raise ValueError("changed start for control D")
    if len(suspect) != 13:
        raise ValueError("review weekly anomalies")
    doc["chainlead_available_at"] = max(clocks).isoformat()
    return days, prices, suspect, coverage, min(clocks).date()
