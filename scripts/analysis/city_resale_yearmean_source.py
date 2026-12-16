"""Read the Jan-to-date comparison only, not the fixed base or January column."""

import argparse
import json
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import HOLDOUT_CITIES

from .city_newhome_dual_source import tick
from .city_resale_leadgap import calendars
from .city_resale_repair import KEYS
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_resale_trail import corrected
from .run_city_transfer import SOURCE, SOURCE_SHA
from .run_city_transfer_source import load

PARENT = "city-resale-lagfront-20261215-v1.json"
PARENT_SHA = "634ce89a7448eaaae606443f9d083d0ae0a2bb8485ce4353c7583e098792b5dc"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_YEARMEAN_PROTOCOL_20261215.md"
PROTOCOL_SHA = "1a491bbc726af8a132cc056c2507cda117ea4225831e7ca8ba9d39cfb0b51518"

MODULE = "scripts/analysis/city_resale_yearmean_source.py"


def parse(rows, month):
    if (
        month == 1
        or rows[0] != ["城市", "环比", "同比", f"1-{month}月平均"] * 2
        or rows[1] != ["上月=100", "上年同月=100", "上年同期=100"] * 2
    ):
        raise ValueError("not a year-to-date table")
    values = {}
    for row in rows[2:]:
        if len(row) != 8:
            raise ValueError("unexpected row width")
        for i in (0, 4):
            k = row[i]
            if k not in KEYS:
                continue
            if k in values:
                raise ValueError("duplicate city")
            values[k] = [tick(x) for x in row[i + 1 : i + 4]]
    if set(values) != KEYS or KEYS.intersection(HOLDOUT_CITIES):
        raise ValueError("incomplete panel")
    return values


def extract(page, d, kind):
    name = "新建商品住宅" if kind == "new" else "二手住宅"
    title = f"{d.year}年{d.month}月70个大中城市{name}销售价格指数"
    copies = [parse(rows, d.month) for ctx, rows in page.tables if ctx.endswith(title)]
    if len(copies) != 2 or copies[0] != copies[1]:
        raise ValueError((str(d), kind, "inconsistent layouts", len(copies)))
    return copies[0]


def build(index):
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if doc["inputs"][SOURCE.name] != SOURCE_SHA:
        raise ValueError("wrong archive")
    refs = json.loads(_verified(SOURCE, SOURCE_SHA))["sources"]
    files = json.loads(index.read_bytes())
    if files.keys() != {
        h for r in refs for t in ("size_pages", "market_pages") for h in r[t]
    }:
        raise ValueError("cache inventory")
    panels = calendars(doc, books)
    result = {}
    for d, anchor in books[0].items():
        if d.year < 2023 or d.month == 1:
            continue
        pages = anchor["market_pages"]
        if len(pages) != 1:
            raise ValueError("unexpected page count")
        h = next(iter(pages))
        page = load(index.resolve().parent, files[h], h)
        ticks = {}
        for i, kind in enumerate(("resale", "new")):
            data = extract(page, d, kind)
            known = {}
            for pair in panels:
                r = pair[i][d]
                if (
                    r["market_pages"] != pages
                    or r["public_by_day"] != anchor["public_by_day"]
                ):
                    raise ValueError("different source")
                # The resale anchor reserves a third slot for the old fixed base.
                known.update({k: v[:2] for k, v in r["ticks"].items()})
            if {k: v[:2] for k, v in data.items()} != known:
                raise ValueError((str(d), kind, "different monthly or annual columns"))
            ticks[kind] = {k: v[2] for k, v in data.items()}
        result[str(d)[:7]] = {
            "public_by_day": anchor["public_by_day"],
            "pages": pages,
            "ticks": ticks,
        }
    if len(result) != 42:
        raise ValueError("incomplete year-to-date series")
    return {
        "kind": "city_resale_yearmean_source_v1",
        "sources": result,
        "protocol_sha256": PROTOCOL_SHA,
        "source_sha256": sha256((ROOT / MODULE).read_bytes()).hexdigest(),
        "parent_sha256": PARENT_SHA,
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "basis": "same_period_last_year_1000",
        "historical_vintage_verified": False,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("--cache-index", type=Path, required=True)
    cli.add_argument("--output", required=True)
    args = cli.parse_args()
    path = safe_output(args.output)
    raw = (
        json.dumps(build(args.cache_index), ensure_ascii=False, allow_nan=False) + "\n"
    ).encode()
    with path.open("xb") as f:
        f.write(raw)
    print(path, sha256(raw).hexdigest())
