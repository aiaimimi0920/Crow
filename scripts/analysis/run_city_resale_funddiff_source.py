"""Extract printed cumulative buyer funds; do not infer monthly loan issuance."""

import argparse
import json
import re
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.city_reference import Tables

from .city_sales_source import YUEYANG, release, source, tenths, unique
from .market_release_2026 import BEIJING
from .run_city_buyer_funds_source import ADVANCES, MORTGAGES, deposit
from .run_city_pressure_gap import FOLDER
from .run_city_regime import _verified
from .run_city_resale_pipeline import FACTS, FACTS_SHA
from .run_city_resale_pipeline_source import extract
from .run_city_sales_source import GAPS, INDEX, INDEX_SHA

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDDIFF_PROTOCOL_20261214.md"
PROTOCOL_SHA = "7b33fbb6999021db166b114de75c01b7859600440f3b35d9a37084f02bba7af9"


def amounts(page, r):
    day = date.fromisoformat(r["observation_month"] + "-01")
    kind = source(r["source_url"])
    if (
        release(page, day, kind).isoformat() != r["public_by_day"]
        or extract(page, r) != r["residential_supply"]
        or deposit(page, kind, r["observation_month"]) != r["deposit_yoy_tenths"]
    ):
        raise ValueError("unmatched release evidence")
    expected = [r["deposit_yoy_tenths"], r["mortgage_yoy_tenths"]]
    if r["observation_month"] == "2013-03" and expected == [None, None]:
        return None
    copies = []
    for _, table in page.tables:
        rows = [
            row[1:-1]
            if r["observation_month"] == "2013-05"
            and len(row) == 5
            and row[0] == row[-1] == ""
            else row
            for row in table
        ]
        if not any(row and row[0] in MORTGAGES for row in rows):
            continue
        i = unique(
            [j for j, row in enumerate(rows) if row and row[0] in ADVANCES], "advances"
        )
        block = rows[i : i + 2]
        if (
            len(block) != 2
            or any(
                len(row) != 3 or not re.fullmatch("[1-9][0-9]*", row[1])
                for row in block
            )
            or block[1][0] not in MORTGAGES
            or [tenths(row[2]) for row in block] != expected
        ):
            raise ValueError("invalid buyer funds block")
        copies.append([int(row[1]) for row in block])
    if kind == "reprint":
        values = []
        for label, growth in zip(
            ("定金及预收款", "个人按揭贷款"), expected, strict=True
        ):
            n, sign, change = unique(
                re.findall(
                    label + r"([1-9][0-9]*)亿元，(增长|下降)([0-9.]+)%", page.text
                ),
                label,
            )
            if tenths(change) * (1 if sign == "增长" else -1) != growth:
                raise ValueError("different narrative growth")
            values.append(int(n))
        copies.append(values)
    return unique(copies, "cumulative buyer funds")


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
            raise ValueError("invalid source path or duplicate month")
        page = Tables()
        page.feed(
            _verified(path, r["snapshot_sha256"]).decode(
                "gb18030" if r["source_url"] == YUEYANG else "utf-8-sig"
            )
        )
        page.close()
        try:
            levels[m] = amounts(page, r)
        except ValueError as exc:
            raise ValueError(f"{m}: {exc}") from exc
    now = datetime.now(BEIJING)
    if now < datetime.fromisoformat(prior["input_available_at"]):
        raise ValueError("input not yet available")
    return {
        "kind": "city_resale_funddiff_source_v1",
        "historical_vintage_verified": False,
        "input_available_at": now.isoformat(),
        "protocol_sha256": PROTOCOL_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "parent_sha256": FACTS_SHA,
        "basis": ["deposit_ytd_100m_cny", "mortgage_ytd_100m_cny"],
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
