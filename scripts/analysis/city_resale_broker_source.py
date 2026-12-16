"""Pair the two mainland brokers only after their business mix is documented."""

import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT

from .city_resale_citybank_source import FACTS, HOST, LAST, price
from .run_city_regime import _verified

SHEET = "docs/analysis/six-month/CITY_RESALE_BROKER_SOURCES_20261216.json"
CAL_SHA = "95c6a5d905554d18e8241de9bb66f85a6add438360a0cedb35dbe536171f7687"
ISSUERS = {
    "sz000560": (
        "我爱我家",
        "2018-08-30/1205357885",
        "51a8e6e00fcc198499cb72c937d595c6621eb8915acaa43f6ed994dd00d6d5c3",
    ),
    "sz002285": (
        "世联行",
        "2018-08-22/1205314549",
        "51ac84337d0d932338c9d24ea77761a734f732ea1694cc6b228e217dedc62dfb",
    ),
}


def calendar():
    return [
        d for d in json.loads(_verified(ROOT / FACTS, CAL_SHA))["days"] if d >= "2018"
    ]


def parse(obj, sym, freq, start, end):
    q = obj["data"][sym]
    if obj["code"] != 0 or q["qt"][sym][1:3] != [ISSUERS[sym][0], sym[2:]]:
        raise ValueError("unexpected broker")
    rows = {}
    for r in q[freq]:
        d = date.fromisoformat(r[0]).isoformat()
        o, c, h, low = map(price, r[1:5])
        if d in rows or not start <= d <= end or not low <= min(o, c) <= max(o, c) <= h:
            raise ValueError("invalid broker session")
        volume = Decimal(r[5])
        if not volume.is_finite() or volume <= 0:
            raise ValueError("inactive session")
        rows[d] = [o, c]
    if not 0 < len(rows) < 640 or list(rows) != sorted(rows):
        raise ValueError("truncated or unordered sessions")
    return rows


def extract(root):
    days = calendar()
    data = {}
    for sym, (name, path, digest) in ISSUERS.items():
        _verified(root / (path.split("/")[1] + ".pdf"), digest)
        report = {
            "url": "https://static.cninfo.com.cn/finalpage/" + path + ".PDF",
            "sha256": digest,
        }
        raw, prices = {}, {}
        for tag in ("2018", "2020", "2022", "2024", "2026", "month"):
            monthly = tag == "month"
            freq = "month" if monthly else "day"
            start = "2018-01-01" if monthly else tag + "-01-01"
            end = LAST if monthly else min(LAST, str(int(tag) + 1) + "-12-31")
            p = root / f"{sym}-{tag}.json"
            meta = json.loads(p.with_suffix(".meta.json").read_bytes())
            when = datetime.fromisoformat(meta["retrieved"])
            if (
                meta["url"] != f"{HOST}{sym},{freq},{start},{end},640,"
                or when.utcoffset() != timedelta(hours=8)
                or when > datetime.now(when.tzinfo)
                or when.date() <= date.fromisoformat(end)
            ):
                raise ValueError("invalid broker provenance")
            body = _verified(p, meta["sha256"])
            subset = parse(json.loads(body), sym, freq, start, end)
            raw[tag] = meta
            if monthly:
                first, last = {}, {}
                for d, (o, c) in prices.items():
                    first.setdefault(d[:7], o)
                    last[d[:7]] = [d, c]
                expected = {d: [first[m], c] for m, (d, c) in last.items()}
                if len(subset) != 100 or expected != subset:
                    raise ValueError("daily and monthly broker bars disagree")
            else:
                prices.update(subset)
        if not prices.keys() <= set(days) or max(prices) != LAST:
            raise ValueError("broker session not in calendar")
        data[sym] = {"name": name, "report": report, "raw": raw, "cents": prices}
    return data


if __name__ == "__main__":
    import sys

    body = (
        json.dumps(
            extract(Path(sys.argv[1])), ensure_ascii=False, separators=(",", ":")
        )
        + "\n"
    ).encode()
    with (ROOT / SHEET).open("xb") as f:
        f.write(body)
    print(sha256(body).hexdigest())
