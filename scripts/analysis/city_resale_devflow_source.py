"""Attach highs, lows and volume hundredths from the immutable DEVQUOTE responses."""

import json
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256

from .city_resale_citybank_source import price
from .city_resale_devquote_source import FACTS as QUOTES
from .city_resale_localbond_source import read

FACTS = "docs/analysis/six-month/CITY_RESALE_DEVFLOW_SOURCES_20261216.json"
QUOTES_SHA = "ac2bf6342b5f324c5be44c1e651b388485c97f2ff2694a772b21827e610c6e57"


def quantity(v):
    units = Decimal(v) * 100
    if not units.is_finite() or not 0 < units < 10**14 or int(units) != units:
        raise ValueError("invalid volume hundredths")
    return int(units)


def extra(root, code, source):
    sym = ("sh" if code.startswith("6") else "sz") + code
    data = {}
    months = {}
    check = {}
    for tag, meta in source["raw"].items():
        name = f"{code}-{tag}.json"
        b, ref = read(root, name, name + ".meta", meta["url"])
        if ref != meta:
            raise ValueError("different input")
        f = "month" if tag == "month" else "day"
        target = months if tag == "month" else check if tag == "dec" else data
        for day, o, c, h, l, v, *_ in json.loads(b)["data"][sym][f]:
            if day in target:
                raise ValueError("duplicate day")
            if f == "day" and [price(o), price(c)] != source["cents"][day]:
                raise ValueError("different quote")
            target[day] = [price(h), price(l), quantity(v)]
    if data.keys() != source["cents"].keys():
        raise ValueError("partial sessions")
    by = defaultdict(list)
    for d, val in data.items():
        by[d[:7]].append((d, *val))
    if code == "600322" and check != {d: values for d, *values in by.pop("2024-12")}:
        raise ValueError("unmatched suspension month")
    calculated = {
        max(v)[0]: [max(x[1] for x in v), min(x[2] for x in v), sum(x[3] for x in v)]
        for v in by.values()
    }
    if calculated != months:
        raise ValueError("unmatched monthly range or volume")
    return data


def prepare(root, raw):
    if sha256(raw).hexdigest() != QUOTES_SHA:
        raise ValueError("different source")
    companies = json.loads(raw)["companies"]
    return {
        "quotes_sha": QUOTES_SHA,
        "values": {k: extra(root, k, v) for k, v in companies.items() if v["eligible"]},
    }


if __name__ == "__main__":
    import sys
    from pathlib import Path

    from src.analysis.six_month.__main__ import ROOT

    data = prepare(Path(sys.argv[1]), (ROOT / QUOTES).read_bytes())
    b = (json.dumps(data, separators=(",", ":")) + "\n").encode()
    with (ROOT / FACTS).open("xb") as f:
        f.write(b)
    print(sha256(b).hexdigest())
