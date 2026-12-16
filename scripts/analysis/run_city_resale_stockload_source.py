"""Recover residential sales area, not aggregate commodity building sales."""

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.city_reference import Tables

from .city_sales_source import EN_AREA, YUEYANG, source, tenths, unique
from .market_release_2026 import BEIJING
from .run_city_inventory_cover_source import ABSENT, read_stock
from .run_city_pressure_gap import FOLDER
from .run_city_regime import _verified
from .run_city_resale_pipeline import FACTS, FACTS_SHA
from .run_city_resale_value_source import read_table
from .run_city_sales_source import GAPS, INDEX, INDEX_SHA

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_STOCKLOAD_PROTOCOL_20261214.md"
PROTOCOL_SHA = "d876169cafa7711a50401538423820ebd1a7b77f97a4382bcbfc60fa764aac32"
BASIS = "residential_area_sold_ytd_10k_sqm"
CN = ("商品房销售面积（万平方米）", "新建商品房销售面积（万平方米）")


def area(rows, english, rate):
    names = (EN_AREA,) if english else CN
    ids = [i for i, row in enumerate(rows) if row and row[0] in names]
    if not ids:
        return None
    i = unique(ids, "residential area total")
    child = "Ofwhich:ResidentialBuildings" if english else "其中：住宅"
    if (
        i + 1 >= len(rows)
        or len(rows[i]) != 3
        or len(rows[i + 1]) != 3
        or rows[i + 1][0] != child
        or tenths(rows[i + 1][2]) != rate
    ):
        raise ValueError("unmatched residential sales area")
    total, homes = rows[i][1], rows[i + 1][1]
    if not all(re.fullmatch("[1-9][0-9]*", x) for x in (total, homes)) or int(
        homes
    ) > int(total):
        raise ValueError("invalid residential sales subtotal")
    return int(homes)


def extract(page, r):
    m = r["observation_month"]
    kind = source(r["source_url"])
    stock = read_stock(page, m, kind)
    if (stock or (None, None)) != (r["unsold_10k_sqm"], r["unsold_yoy_tenths"]):
        raise ValueError("different inventory")
    english = kind == "english"
    copies = []
    for _, table in page.tables:
        rows = [
            z[1:-1] if m == "2013-05" and len(z) == 5 and z[0] == z[-1] == "" else z
            for z in table
        ]
        value = area(rows, english, r["residential_yoy_tenths"])
        if value is not None:
            anchor = (r["residential_yoy_tenths"], r["mortgage_yoy_tenths"])
            if read_table(rows, english, anchor, m) != (
                r["sales_value_yoy_tenths"],
                r["home_value_yoy_tenths"],
            ):
                raise ValueError("different sales table")
            copies.append(value)
    if m in ABSENT:
        if copies:
            raise ValueError("unexpected sales table in reprint")
        return None
    return unique(copies, "residential sales area")


def build(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    index = json.loads(_verified(INDEX, INDEX_SHA))
    levels = {}
    for r in prior["sources"]:
        m = r["observation_month"]
        base = FOLDER if m in GAPS else cache
        name = f"report-{m}.html" if m in GAPS else index[m]["file"]
        path = (base / name).resolve()
        if path.parent != base.resolve() or m in levels:
            raise ValueError("invalid release location or duplicate")
        page = Tables()
        page.feed(
            _verified(path, r["snapshot_sha256"]).decode(
                "gb18030" if r["source_url"] == YUEYANG else "utf-8-sig"
            )
        )
        page.close()
        try:
            levels[m] = extract(page, r)
        except ValueError as exc:
            raise ValueError(f"{m}: {exc}") from exc
    now = datetime.now(BEIJING)
    if now < datetime.fromisoformat(prior["input_available_at"]):
        raise ValueError("input not yet available")
    return {
        "kind": "city_resale_stockload_source_v1",
        "historical_vintage_verified": False,
        "input_available_at": now.isoformat(),
        "protocol_sha256": PROTOCOL_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "parent_sha256": FACTS_SHA,
        "basis": BASIS,
        "levels": levels,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    raw = (
        json.dumps(build(args.cache), ensure_ascii=False, allow_nan=False, indent=2)
        + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())
