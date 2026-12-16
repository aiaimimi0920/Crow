"""Extract buyer advances and the contemporaneous climate print from locked releases."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.city_reference import Tables

from .city_sales_source import YUEYANG, tenths, unique
from .market_release_2026 import BEIJING
from .run_city_pressure_gap import FOLDER, review
from .run_city_pressure_gap import INDEX_SHA as SUPPLEMENT_SHA
from .run_city_regime import _verified
from .run_city_sales import SOURCE, SOURCE_SHA
from .run_city_sales_source import GAPS, INDEX, INDEX_SHA, MONTHS, audit

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_BUYER_FUNDS_PROTOCOL_20261213.md"
PROTOCOL_SHA = "0dca12de3b1b5e35822d89d1ef3dbc1ceeabb81b3c8256c8cd75bf73b328f3fa"
CLIMATE = (
    r"(?:国房景气指数”(?:，今年起发布的是基期修定后的值)?）为|"
    r"climateindex(?:\(thevaluereleasedfromthisyearwasafterrevisedbythebasedperiod\))?was)"
    r"([0-9]+\.[0-9]{1,2})(?![0-9])"
)
ADVANCES = (
    "定金及预收款",
    "其中：定金及预收款",
    "DepositsandAdvancePayments",
    "OfWhich:DepositsandAdvantagePayments",
)
MORTGAGES = ("个人按揭贷款", "PersonalMortgage", "PersonalMortgageLoans")


def deposit(page: Tables, kind: str, month: str) -> int | None:
    if month == "2013-03":
        if "定金" in page.text:
            raise ValueError("review missing advances")
        return None
    # audit/review already checked the table period, growth column and funds block.
    copies = []
    for _, table in page.tables:
        rows = [
            r[1:-1] if month == "2013-05" and len(r) == 5 and r[0] == r[-1] == "" else r
            for r in table
        ]
        if not any(r and r[0] in MORTGAGES for r in rows):
            continue
        i = unique(
            [j for j, r in enumerate(rows) if r and r[0] in ADVANCES],
            "advance payment row",
        )
        if (
            len(rows[i]) != 3
            or i + 1 >= len(rows)
            or not rows[i + 1]
            or rows[i + 1][0] not in MORTGAGES
        ):
            raise ValueError("advance payments outside funds block")
        copies.append(tenths(rows[i][2]))
    if not copies and kind != "reprint":
        raise ValueError("missing funds table")
    if kind != "english":
        words = re.findall(r"定金及预收款[0-9]+亿元，(增长|下降)([0-9.]+)%", page.text)
        copies.append(
            unique(
                [tenths(n) * (1 if s == "增长" else -1) for s, n in words],
                "deposit text",
            )
        )
    return unique(copies, "advance payment growth")


def climate(text: str, month: str) -> int | None:
    values = re.findall(CLIMATE, text, re.IGNORECASE)
    if month >= "2026-02":
        if values or "景气指数" in text:
            raise ValueError("review climate coverage")
        return None
    return int(Decimal(unique(values, "climate print")) * 100)


def build(cache: Path) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(SOURCE, SOURCE_SHA))
    index = json.loads(_verified(INDEX, INDEX_SHA))
    extra = json.loads(_verified(FOLDER / "index.json", SUPPLEMENT_SHA))
    if tuple(index) != MONTHS or tuple(extra) != GAPS:
        raise ValueError("changed publication list")
    prior = {r["observation_month"]: r for r in old["sources"]}
    rows = []
    for month, info in sorted({**index, **extra}.items()):
        if month in extra:
            raw = _verified(FOLDER / f"report-{month}.html", info["sha256"])
            row = review(raw, month, info)
        else:
            row = audit(cache, month, info)
            if any(prior[month][k] != v for k, v in row.items()):
                raise ValueError("changed sales evidence")
            raw = _verified(cache / info["file"], info["sha256"])
        page = Tables()
        page.feed(raw.decode("gb18030" if info["url"] == YUEYANG else "utf-8-sig"))
        page.close()
        rows.append(
            {
                **row,
                "deposit_yoy_tenths": deposit(
                    page, row.get("source_kind", "nbs"), month
                ),
                "climate_hundredths": climate(page.text, month),
            }
        )
    now = datetime.now(BEIJING)
    for r in rows:
        if datetime.fromisoformat(r["retrieved_at"]) > now:
            raise ValueError("verification before acquisition")
        r["input_available_at"] = now.isoformat()
    code = dict(old["code_sha256"])
    for file, h in code.items():
        _verified(ROOT / file, h)
    for name in (
        "run_city_buyer_funds_source",
        "run_city_pressure_gap",
        "run_city_sales",
    ):
        file = f"scripts/analysis/{name}.py"
        code[file] = sha256((ROOT / file).read_bytes()).hexdigest()
    return {
        "kind": "buyer_funds_source_v1",
        "historical_vintage_verified": False,
        "protocol_sha256": PROTOCOL_SHA,
        "input_available_at": now.isoformat(),
        "inputs": {
            SOURCE.name: SOURCE_SHA,
            INDEX.name: INDEX_SHA,
            FOLDER.name + "/index.json": SUPPLEMENT_SHA,
        },
        "code_sha256": code,
        "sources": rows,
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
