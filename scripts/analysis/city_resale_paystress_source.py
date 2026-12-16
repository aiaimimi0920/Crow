"""Recheck nominal YTD disposable-income growth from rate-report PDF pages."""

import argparse
import json
import re
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT

from .city_resale_mortgagecost import register
from .city_resale_mortgagecost_source import CSV
from .run_city_regime import _verified
from .run_city_resale_mortgagecost import SOURCE_SHA

TABLE = ROOT / "docs/analysis/six-month/CITY_RESALE_PAYSTRESS_SOURCES_20261215.json"
IMPLICIT = ("2018Q4", "2019Q1")
SPLIT = "2017Q4"


def scopes(q):
    return [
        s
        for s, a, b in (("urban", "2010Q3", "2017Q2"), ("national", "2016Q4", "2025Q4"))
        if a <= q <= b
    ]


def extract(q, scope, pages):
    head = r"城镇居民(?:家庭)?人均" if scope == "urban" else "全国居民人均"
    if scope == "urban" and q == "2017Q1":
        head = "城镇和农村居民人均"
    elif scope == "national" and q in IMPLICIT:
        head = {"2018Q4": "2018年居民人均", "2019Q1": "第一季度，居民人均"}[q]
    elif scope == "national" and q == SPLIT:
        head = "全国居民人48均"
    pattern = (
        head
        + r"可支配收入(?:为?[0-9.]+万?元，)?(?:同比|比上年)?(?:名义)?(?:分别)?增长([0-9]+(?:\.[0-9])?)[％%]"
    )
    if q == SPLIT:
        if not pages[52].endswith("全国居民人") or not pages[53].startswith(
            "48均可支配收入"
        ):
            raise ValueError("unexpected page break")
        pages = pages[:52] + [pages[52] + pages[53]]
    matches = [
        (i, m) for i, text in enumerate(pages, 1) for m in re.finditer(pattern, text)
    ]
    if len(matches) != 1:
        raise ValueError((q, scope, len(matches)))
    i, m = matches[0]
    return {
        "scope": scope,
        "page": "53-54" if q == SPLIT else str(i),
        "nominal_pct": m[1],
        "excerpt": m[0].replace("人48均", "人均"),
        "implicit": q in IMPLICIT,
        "page_split": q == SPLIT,
    }


def rates():
    return register(_verified(CSV, SOURCE_SHA))


def rebuild(folder):
    import pymupdf

    entries = {}
    for row in rates().values():
        q = row["quarter"]
        if not scopes(q):
            continue
        data = _verified(folder / (q + ".pdf"), row["pdf_sha256"])
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            pages = ["".join(p.get_text().split()) for p in doc]
        entries[q] = {
            **{k: row[k] for k in ("pdf", "pdf_sha256", "strict", "retrieved")},
            "income": {s: extract(q, s, pages) for s in scopes(q)},
        }
    return entries


def join(table, series):
    expected = {row["quarter"] for row in series.values() if scopes(row["quarter"])}
    if table.keys() != expected:
        raise ValueError("incomplete income table")
    for row in series.values():
        q = row["quarter"]
        if q not in table:
            continue
        item = table[q]
        if any(
            row[k] != item[k] for k in ("pdf", "pdf_sha256", "strict", "retrieved")
        ) or set(item["income"]) != set(scopes(q)):
            raise ValueError("different report or population")
        row["income"] = item["income"]
    return series


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--copies", type=Path, required=True)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    evidence = rebuild(args.copies)
    join(evidence, rates())
    data = (json.dumps(evidence, ensure_ascii=False, indent=2) + "\n").encode()
    if args.create:
        with TABLE.open("xb") as out:
            out.write(data)
    if TABLE.read_bytes() != data:
        raise ValueError("different extraction")
    print(sha256(data).hexdigest())
