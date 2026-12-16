"""Extract commercial new-build size bands; never infer commercial scope from English titles."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.city_reference import Tables

from .city_barometer_source import no_trade_note
from .city_breadth_source import BANDS, _stride
from .city_newhome_dual_source import PANEL, extract, tick
from .city_precision_source import _chinese
from .city_transfer_tables import EN_MONTHS
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_revision_newhome import DUAL, DUAL_SHA
from .run_city_transfer import SOURCE, SOURCE_SHA
from .run_city_transfer_source import MONTHS, load

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PAIRED_BANDS_PROTOCOL_20261213.md"
PROTOCOL_SHA = "ee3f73f94a10462999186907781bbff7717f7ba22b5be8de66207eb53fbac6c3"
TITLE = re.compile(
    r"表[345]：([0-9]{4})年([0-9]{1,2})月70个大中城市新建商品住宅(?:分类价格指数|销售价格分类指数)(?:（([一二])）)?$"
)


def parts(page: Tables, m: str) -> list:
    found = {}
    for ctx, rows in page.tables:
        if not rows:
            continue
        inline = len(rows[0]) == 1 and rows[0][0].startswith("表")
        heading = TITLE.search(rows[0][0] if inline else ctx)
        if not heading:
            continue
        part = heading[3] or "whole"
        body = rows[int(inline) :]
        if f"{heading[1]}-{int(heading[2]):02d}" != m or (
            part in found and body != found[part]
        ):
            raise ValueError(f"{m}: conflicting new-home tables")
        found[part] = body
    if set(found) not in ({"whole"}, {"一", "二"}) or m in EN_MONTHS:
        raise ValueError(f"{m}: incomplete commercial tables")
    result = []
    for body in found.values():
        if m == "2013-01":
            if "环比以上月价格为100" not in page.text or body[:2] != [
                ["城市", *BANDS],
                ["环比", "同比", "定基"] * 3,
            ]:
                raise ValueError("invalid January columns")
            rows, stride = body[2:], 3
        elif m < "2019-12":
            rows, stride = _chinese(page, m, body), 3
        else:
            rows, stride = body[3:], _stride(body)
        if len(rows) * len(found) != 70:
            raise ValueError(f"{m}: truncated size table")
        result.append((rows, stride))
    return result


def select(page: Tables, m: str) -> dict:
    noted = no_trade_note(page.text)
    values = {}
    for rows, stride in parts(page, m):
        for r in rows:
            if not r or r[0] not in PANEL:
                continue
            k = r[0]
            if k in values or len(r) != 1 + 3 * stride:
                raise ValueError(f"{m}: duplicate city or bad width")
            values[k] = [
                None if v in ("--", "—") and noted else tick(v) for v in r[1::stride]
            ]
    if values.keys() != set(PANEL):
        raise ValueError(f"{m}: missing size row")
    return values


def reconcile(copies: list[dict]) -> dict:
    if not copies or len(copies) > 2 or any(c.keys() != set(PANEL) for c in copies):
        raise ValueError("missing or unexpected size copies")
    return {
        k: [
            v if v == w else None
            for v, w in zip(copies[0][k], copies[-1][k], strict=True)
        ]
        for k in PANEL
    }


def build(cache_index: Path) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    dual = json.loads(_verified(DUAL, DUAL_SHA))
    prior = json.loads(_verified(SOURCE, SOURCE_SHA))
    files = json.loads(cache_index.read_bytes())
    inventory = {
        h
        for r in prior["sources"]
        for field in ("market_pages", "size_pages")
        for h in r[field]
    }
    if (
        not isinstance(files, dict)
        or files.keys() != inventory
        or len(inventory) != 172
    ):
        raise ValueError("unmatched bulletin inventory")
    rows = []
    for m, s, r in zip(MONTHS, dual["sources"], prior["sources"], strict=True):
        if s["observation_month"] != m or any(
            s[k] != r[k] for k in ("observation_month", "market_pages", "public_by_day")
        ):
            raise ValueError("unmatched market anchors")
        if m in EN_MONTHS:
            continue
        pages = r["size_pages"] if m == "2017-02" else s["market_pages"]
        copies = []
        for h in pages:
            page = load(cache_index.resolve().parent, files[h], h)
            if extract(page, m) != s["ticks"]:
                raise ValueError(f"{m}: new-home anchor mismatch")
            copies.append(select(page, m))
        rows.append(
            {
                "observation_month": m,
                "public_by_day": s["public_by_day"],
                "pages": pages,
                "ticks": reconcile(copies),
            }
        )
    file = "scripts/analysis/city_paired_bands_source.py"
    return {
        "kind": "city_paired_bands_source_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "historical_vintage_verified": False,
        "inputs": {SOURCE.name: SOURCE_SHA, DUAL.name: DUAL_SHA},
        "code_sha256": {file: sha256((ROOT / file).read_bytes()).hexdigest()},
        "bands": BANDS,
        "basis": "previous_month_1000",
        "sources": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache-index", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    raw = (
        json.dumps(
            build(args.cache_index), ensure_ascii=False, allow_nan=False, indent=2
        )
        + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
