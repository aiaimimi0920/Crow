"""Audit CNI banking quotes and paired daily turnover, without rewriting the existing tape."""

import json
from collections import defaultdict
from datetime import date
from decimal import Decimal

from .city_equity_source import CODES, COLUMNS, CONFLICT, INDEX_SHA, load, reconcile
from .run_city_equity import BUNDLE
from .run_city_regime import _verified

BANK = "399431"
LAUNCH = date(2014, 12, 30)
FOLDER = BUNDLE.parent / "cni-bank-20261215-v1"
DIGEST = "2327cabd8f5194b84d6a2733e922ee5eb658e0822109c1cead1f0ba5f0a1722d"
NAMES = {**CODES, BANK: "国证银行"}
DELTA = {
    BANK: ("35.87", "514.21"),
    "399393": ("57.49", "496.09"),
    "399317": ("2188.57", "17016.56"),
}


def parse(raw, code, daily):
    obj = json.loads(raw, parse_int=Decimal, parse_float=Decimal)
    data = obj["data"]
    rows = data["data"]
    if (
        obj["code"] != 200
        or data["indexCode"] != code
        or data["indexName"] != NAMES[code]
        or data["item"] != COLUMNS
        or not rows
        or len(rows) != obj["total"]
    ):
        raise ValueError("unexpected quote source")
    out = {}
    prev = None
    for row in reversed(rows):
        if len(row) != len(COLUMNS):
            raise ValueError("bad quote width")
        day = date.fromisoformat(row[0])
        close, amt, qty = row[5], row[8], row[9]
        gap = not daily and code == "399317" and str(day)[:7] in ("2014-12", "2015-01")
        if (qty is None) != gap or any(
            not isinstance(x, Decimal) or not x.is_finite() or x <= 0
            for x in ([close, amt] if gap else [close, amt, qty])
        ):
            raise ValueError("missing or invalid close/turnover")
        if prev is not None and day <= prev:
            raise ValueError("out of order or duplicate")
        if daily:
            if row[1] != close or not row[4] <= close <= row[2] or day.weekday() > 4:
                raise ValueError("invalid daily close")
            if prev is not None and abs(close - out[prev][0] - row[6]) > Decimal(
                "0.001"
            ):
                raise ValueError("change mismatch")
        out[day] = (close, amt, qty)
        prev = day
    return out


def compare(code, daily, monthly):
    closes = {d: v[0] for d, v in daily.items()}
    ends = reconcile(closes, {d: v[0] for d, v in monthly.items()})
    if {d for d in ends if closes[d] != ends[d]} != {CONFLICT}:
        raise ValueError("unexpected conflicting month")
    groups = defaultdict(list)
    for d, values in daily.items():
        groups[str(d)[:7]].append(values)
    for stamp, m in monthly.items():
        key = str(stamp)[:7]
        if key == "2012-08" and code == "399317":
            continue
        rows = groups[key]
        for j in (1, 2):
            if m[j] is None:
                continue
            delta = sum(r[j] for r in rows) - m[j]
            if stamp == CONFLICT:
                if delta != Decimal(DELTA[code][j - 1]):
                    raise ValueError("changed turnover discrepancy")
            elif abs(delta) > Decimal("0.005") * (len(rows) + 1):
                raise ValueError("unexpected turnover discrepancy")


def market():
    quotes, old = load(BUNDLE)
    bank = json.loads(_verified(FOLDER / "index.json", DIGEST))
    inputs = {
        BUNDLE.name + "/index.json": INDEX_SHA,
        FOLDER.name + "/index.json": DIGEST,
    }
    data = {}
    for path, index in ((BUNDLE, old), (FOLDER, bank)):
        for name, meta in index.items():
            raw = _verified(path / name, meta["sha256"])
            inputs[path.name + "/" + name] = meta["sha256"]
            if name.endswith(".json"):
                data[name] = parse(raw, name[:6], name.endswith("-day.json"))
    series = {}
    for code in NAMES:
        days = data[code + "-day.json"]
        compare(code, days, data[code + "-month.json"])
        wanted = tuple(d for d in quotes.dates if code != BANK or d >= LAUNCH)
        if tuple(days) != wanted:
            raise ValueError("trading dates differ")
        series[code] = days
    dates = tuple(series[BANK])
    if len(dates) != 2753 or dates[0] != LAUNCH:
        raise ValueError("wrong launch coverage")
    return dates, series, inputs, max(v["taken_at"] for v in bank.values())
