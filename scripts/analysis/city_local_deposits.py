"""Audit local RMB household deposit balances in pinned Beijing and Xiamen releases."""

from __future__ import annotations

import argparse
import io
import json
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256
from importlib import import_module
from pathlib import Path
from urllib.parse import unquote

from src.analysis.six_month.__main__ import ROOT, safe_output

from . import city_beijing_credit_source as bj
from . import city_xiamen_credit_source as xm
from .market_release_2026 import BEIJING as TZ
from .run_city_beijing_credit import LOCAL as BEIJING
from .run_city_credit_vintage import filename_day
from .run_city_regime import _verified
from .run_city_xiamen_credit import LOCAL as XIAMEN
from .run_city_xiamen_credit import LOCAL_SHA as XIAMEN_SHA

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_LOCAL_LIQUIDITY_PROTOCOL_20261213.md"
PROTOCOL_SHA = "ac5416837e8431433a5c8230de4b638c64115bc3f55d1ac0372e55ad74ddb618"
BEIJING_SHA = "b5b48ca7e3a7e0e702c89396ac2eb949779ba7b0e5f44d64caaf9f1ea0833d2b"
# Manually checked PDF page 1, household deposits, RMB balance column.
PDF_BALANCES = {"2016-01": 209885, "2016-03": 213642}


def units(v: Decimal) -> int:
    return int((100 * v).to_integral_value(rounding=ROUND_HALF_UP))


def beijing(rows: list, month: str) -> tuple[int, int]:
    labels = ["".join(str(r[0]).split()) for r in rows]
    new = month >= "2025-01"
    start = 6 if new else 5
    i = int(month[-2:]) if new else 1
    if labels.count("1.住户存款") != 1 or labels[start - 2 : start + 3] != [
        "各项存款" if new else "各项存款合计",
        "（一）境内存款",
        "1.住户存款",
        "（1）活期存款",
        "（2）定期及其他存款",
    ]:
        raise ValueError("unexpected deposit block")
    group = rows[start : start + 3]
    if new and any(v != "" for row in group for v in row[i + 1 :]):
        raise ValueError("unexpected future deposit column")
    total, demand, time = [bj.amount(r[i]) for r in group]
    if abs(total - demand - time) > Decimal("0.000001"):
        raise ValueError("unreconciled deposits")
    return units(total), units(demand)


def xiamen(rows: list) -> int:
    labels = [str(row[0]).strip() for row in rows]
    if labels.count("⒈住户存款") != 1 or labels[3:7] != [
        "一、各项存款",
        "㈠境内存款",
        "⒈住户存款",
        "⒉非金融企业存款",
    ]:
        raise ValueError("unexpected Xiamen deposit block")
    return units(bj.amount(rows[5][2]))


def account(cache: Path, row: dict, capital: bool) -> dict:
    link = row["attachment_url"]
    month = row["observation_month"]
    raw = bj.read(cache, unquote(link)) if capital else xm.read(cache, link)
    if sha256(raw).hexdigest() != row["attachment_sha256"]:
        raise ValueError("changed workbook")
    demand: int | None = None
    if capital:
        rows = bj.table(raw, link.endswith(".xlsx"))
        if (
            bj.extract(rows, month)["rmb_long_hundredths_yi"]
            != row["rmb_long_hundredths_yi"]
        ):
            raise ValueError("changed Beijing loan balance")
        deposit, demand = beijing(rows, month)
        day = filename_day(row)
        stamp = day.isoformat() if day else None
    else:
        stamp = row["filename_day"]
        if month in xm.PDF:
            if row["attachment_sha256"] != xm.PDF[month][0]:
                raise ValueError("changed Xiamen PDF")
            deposit = PDF_BALANCES[month]
        else:
            book = import_module("python_calamine").CalamineWorkbook.from_filelike(
                io.BytesIO(raw)
            )
            sheets = [
                s.to_python()
                for k in book.sheet_names
                if (s := book.get_sheet_by_name(k)).end and s.end[1] == 3
            ]
            if (
                len(sheets) != 1
                or xm.extract(sheets[0], month) != row["rmb_long_hundredths_yi"]
            ):
                raise ValueError("changed Xiamen loan balance")
            deposit = xiamen(sheets[0])
    return {
        **row,
        "filename_day": stamp,
        "public_by_day": max(stamp or "", row["published_at"][:10]),
        "saving": deposit,
        "demand": demand,
        "loan": row["rmb_long_hundredths_yi"],
    }


def collect(bc: Path, xc: Path) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    sources = {}
    code = {}
    for city, cache, path, digest, mod in (
        ("北京", bc, BEIJING, BEIJING_SHA, bj),
        ("厦门", xc, XIAMEN, XIAMEN_SHA, xm),
    ):
        prior = json.loads(_verified(path, digest))
        extractor = ROOT / (mod.__name__.replace(".", "/") + ".py")
        _verified(extractor, prior["extractor_sha256"])
        current = mod.collect(cache)
        old = prior.pop("sources")
        new = current.pop("sources")
        if prior != current or any(
            {**a, "input_available_at": b["input_available_at"]} != b
            for a, b in zip(old, new, strict=True)
        ):
            raise ValueError("PBC source, parser or directory changed")
        sources[city] = [account(cache, r, city == "北京") for r in old]
        code[extractor.relative_to(ROOT).as_posix()] = prior["extractor_sha256"]
    now = datetime.now(TZ).isoformat()
    for data in sources.values():
        for row in data:
            row["parent_available_at"] = row["input_available_at"]
            row["input_available_at"] = now
    for module in ("run_city_credit_vintage", "city_local_deposits"):
        file = f"scripts/analysis/{module}.py"
        code[file] = sha256((ROOT / file).read_bytes()).hexdigest()
    return {
        "kind": "city_local_deposits_v1",
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "inputs": {BEIJING.name: BEIJING_SHA, XIAMEN.name: XIAMEN_SHA},
        "protocol_sha256": PROTOCOL_SHA,
        "unit": "0.01亿元",
        "code_sha256": code,
        "input_available_at": now,
        "sources": sources,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--beijing", type=Path, required=True)
    parser.add_argument("--xiamen", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    raw = (
        json.dumps(
            collect(args.beijing, args.xiamen),
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        )
        + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
