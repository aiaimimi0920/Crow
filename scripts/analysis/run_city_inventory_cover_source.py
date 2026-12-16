"""Read residential unsold area and its printed YoY from the exact sales releases."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.city_reference import Tables

from .city_sales_source import CN_HEADERS, EN_HEADER, YUEYANG, source, tenths, unique
from .market_release_2026 import BEIJING
from .run_city_buyer_funds import FUND, FUND_SHA
from .run_city_pressure_gap import FOLDER
from .run_city_regime import _verified
from .run_city_sales_source import GAPS, INDEX

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_INVENTORY_COVER_PROTOCOL_20261213.md"
PROTOCOL_SHA = "d8a315d83ffde0c34eeb677f70c1042241365853887260cb0a0ff41fea1b8236"
ABSENT = (
    "2016-03",
    "2016-08",
    "2016-09",
    "2016-10",
    "2017-02",
    "2017-04",
    "2017-06",
    "2017-07",
    "2017-11",
    "2018-03",
    "2018-05",
    "2018-06",
    "2019-03",
    "2019-08",
)


def read_stock(page: Tables, month: str, kind: str) -> tuple[int, int] | None:
    english = kind == "english"
    parent = (
        "FloorSpaceofCommercialHousingforSale(10,000sq.m)"
        if english
        else "商品房待售面积（万平方米）"
    )
    label = "Ofwhich:ResidentialBuildings" if english else "其中：住宅"
    headers = [EN_HEADER] if english else CN_HEADERS
    copies = []
    for _, table in page.tables:
        rows = [
            r[1:-1] if month == "2013-05" and len(r) == 5 and r[0] == r[-1] == "" else r
            for r in table
        ]
        positions = [i for i, r in enumerate(rows) if r and r[0] == parent]
        if not positions:
            continue
        i = unique(positions, "unsold area block")
        if (
            not any(h in rows[:i] for h in headers)
            or len(rows[i]) != 3
            or i + 1 >= len(rows)
            or len(rows[i + 1]) != 3
            or rows[i + 1][0] != label
        ):
            raise ValueError("unexpected inventory table layout")
        total = rows[i][1]
        _, value, rate = rows[i + 1]
        if not all(re.fullmatch(r"[1-9][0-9]*", v) for v in (value, total)) or int(
            value
        ) > int(total):
            raise ValueError("invalid residential inventory area")
        copies.append((int(value), tenths(rate)))
    if month in ABSENT:
        if copies or kind != "reprint" or "住宅待售面积" not in page.text:
            raise ValueError("review missing residential table")
        return None
    return unique(copies, "residential inventory")


def build(cache: Path) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(FUND, FUND_SHA))
    for file, h in prior["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in prior["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    index = json.loads(_verified(INDEX, prior["inputs"][INDEX.name]))
    result = []
    for r in prior["sources"]:
        m = r["observation_month"]
        if m in GAPS:
            path = FOLDER / f"report-{m}.html"
        else:
            path = (cache / index[m]["file"]).resolve()
            if path.parent != cache.resolve():
                raise ValueError("outside release cache")
        raw = _verified(path, r["snapshot_sha256"])
        page = Tables()
        url = r["source_url"]
        page.feed(raw.decode("gb18030" if url == YUEYANG else "utf-8-sig"))
        page.close()
        pair = read_stock(page, m, source(url))
        result.append(
            {
                **r,
                "unsold_10k_sqm": pair[0] if pair else None,
                "unsold_yoy_tenths": pair[1] if pair else None,
            }
        )
    now = datetime.now(BEIJING)
    if now < datetime.fromisoformat(prior["input_available_at"]):
        raise ValueError("review inventory verification time")
    for item in result:
        item["input_available_at"] = now.isoformat()
    code = dict(prior["code_sha256"])
    for mod in ("run_city_buyer_funds", "run_city_inventory_cover_source"):
        name = f"scripts/analysis/{mod}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    return {
        "kind": "residential_inventory_v1",
        "historical_vintage_verified": False,
        "protocol_sha256": PROTOCOL_SHA,
        "input_available_at": now.isoformat(),
        "missing": ABSENT,
        "inputs": {**prior["inputs"], FUND.name: FUND_SHA},
        "code_sha256": code,
        "sources": result,
    }


def main() -> None:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--cache", required=True, type=Path)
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


if __name__ == "__main__":
    main()
