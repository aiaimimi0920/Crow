"""Check cumulative domestic loans and self-raised funds in official publications."""

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.city_reference import Tables

from .city_sales_source import EN_FUNDS, YUEYANG, source, tenths, unique
from .market_release_2026 import BEIJING
from .run_city_pressure_gap import FOLDER
from .run_city_regime import _verified
from .run_city_resale_funddiff import SOURCE, SOURCE_SHA
from .run_city_resale_funddiff_source import amounts
from .run_city_resale_pipeline import FACTS, FACTS_SHA
from .run_city_sales_source import GAPS, INDEX, INDEX_SHA

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BUILDER_PROTOCOL_20261214.md"
PROTOCOL_SHA = "0ec230776ad171ea6bc22a1c2322f25347d06a9d95263215f7745247268f3fc7"
CONFLICT = {"table": [[9207, 1], [20230, -85]], "text": [[9207, 1], [23230, -85]]}
CN = ("房地产开发企业到位资金（亿元）", "房地产开发企业本年到位资金（亿元）")
BASIS = ("domestic_loans", "self_raised")


def table_values(rows, english):
    parent = (EN_FUNDS,) if english else CN
    names = (
        ("Ofwhich:DomesticLoans", "Self-raisingFunds")
        if english
        else ("其中：国内贷款", "自筹资金")
    )
    ids = [i for i, row in enumerate(rows) if row and row[0] in parent]
    if not ids:
        return None
    start = unique(ids, "developer funding total")
    loan, own = [
        unique([i for i, r in enumerate(rows) if r and r[0] == name], name)
        for name in names
    ]
    if loan != start + 1 or own not in (loan + 1, loan + 2):
        raise ValueError("unexpected developer funding rows")
    block = [rows[j] for j in (start, loan, own)]
    if not all(len(r) == 3 and re.fullmatch("[1-9][0-9]*", r[1]) for r in block):
        raise ValueError("invalid cumulative amount")
    if sum(int(r[1]) for r in block[1:]) > int(block[0][1]):
        raise ValueError("impossible funding subtotal")
    return [[int(r[1]), tenths(r[2])] for r in block[1:]]


def prose(text):
    result = []
    for label in ("国内贷款", "自筹资金"):
        matches = re.findall(
            label + r"([1-9][0-9]*)亿元，(?:同比|比上年)?(增长|下降)([0-9]+\.[0-9])%",
            text,
        )
        n, sign, pct = unique(matches, label)
        result.append([int(n), tenths(pct) * (1 if sign == "增长" else -1)])
    return result


def reconcile(month, copies, narrative):
    if month == "2025-07":
        if (
            unique(copies, "table") != CONFLICT["table"]
            or narrative != CONFLICT["text"]
        ):
            raise ValueError("unexpected July 2025 funding evidence")
        return None
    return unique(
        copies + ([narrative] if narrative else []), "builder amount and growth"
    )


def parse(page, r, buyer):
    if amounts(page, r) != buyer:
        raise ValueError("different buyer funds")
    kind = source(r["source_url"])
    copies = []
    for _, table in page.tables:
        rows = [
            z[1:-1]
            if r["observation_month"] == "2013-05"
            and len(z) == 5
            and z[0] == z[-1] == ""
            else z
            for z in table
        ]
        pair = table_values(rows, kind == "english")
        if pair:
            copies.append(pair)
    if not copies and kind != "reprint":
        raise ValueError("missing official funds table")
    narrative = prose(page.text) if kind != "english" else None
    return reconcile(r["observation_month"], copies, narrative)


def build(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    buyer = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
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
            levels[m] = parse(page, r, buyer["levels"][m])
        except ValueError as exc:
            raise ValueError(f"{m}: {exc}") from exc
    now = datetime.now(BEIJING)
    if now < datetime.fromisoformat(buyer["input_available_at"]):
        raise ValueError("input not yet available")
    return {
        "kind": "city_resale_builder_source_v1",
        "historical_vintage_verified": False,
        "input_available_at": now.isoformat(),
        "protocol_sha256": PROTOCOL_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "parent_sha256": SOURCE_SHA,
        "basis": BASIS,
        "units": ["ytd_100m_cny", "yoy_tenths"],
        "conflicts": {"2025-07": CONFLICT},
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
