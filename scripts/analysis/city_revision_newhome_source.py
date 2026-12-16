"""Verify early commercial new-home price columns in the original public bulletins."""

from __future__ import annotations

import argparse
import csv
import io
import re
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.city_reference import Tables
from src.analysis.six_month.contracts import TRAIN_CITIES

from .city_early_cross_source import ENGLISH, EXTRA, manifest, metadata, tick
from .city_path_history import GB, SOURCES, extract
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REVISION_NEWHOME_PROTOCOL_20261213.md"
PROTOCOL_SHA = "38aa0b4d61a776a799f14acaf94902e356661a71765670a1d30e98013d86cfcb"
CSV = ROOT / "docs/analysis/six-month/CITY_REVISION_NEWHOME_SOURCES_20261213.csv"
GAPS = frozenset(("2011-08", "2012-02"))
CITIES = (*TRAIN_CITIES, *EXTRA)
NAMES = {
    **ENGLISH,
    "Beijing*": "北京",
    "Wuhan": "武汉",
    "Yichang": "宜昌",
    "Wenzhou": "温州",
}
HEADER = [
    "month",
    "public_by_day",
    "input_available_at",
    "sha256_1",
    "sha256_2",
    *CITIES,
]


def select(rows: list[list[str]], english: bool) -> list[int]:
    out = {}
    for row in rows:
        if len(row) != 8:
            raise ValueError("unexpected new-home row")
        for j in (0, 4):
            k = (
                NAMES.get(row[j])
                if english
                else row[j].removesuffix("*").removesuffix("＊")
            )
            if k not in CITIES:
                continue
            if k in out:
                raise ValueError("duplicate city")
            out[k] = tick(row[j + 1])
    if set(out) != set(CITIES):
        raise ValueError(f"incomplete new-home names: {set(CITIES) - set(out)}")
    return [out[k] for k in CITIES]


def parse(m: str, i: int, raw: bytes) -> list[int]:
    if m == "2011-08" and not i:
        raw = raw.replace(b"\xef\xbb\xbf<!-- /8962/", b"<!-- /8962/")
    html = raw.decode("gb18030" if SOURCES[m][i].split("/")[2] in GB else "utf-8-sig")
    en = m in ("2011-11", "2012-01")
    name = (
        "PriceIndicesofNewlyConstructedCommercialResidentialBuildings"
        if en
        else "新建商品住宅价格指数"
    )
    heading = ["Cities" if en else "城市", name] * 2
    labels = (["M/M", "Y/Y", "FixedBase"] if en else ["环比", "同比", "定基"]) * 2
    found = []
    for part in re.findall(r"(?is)<table\b(?:(?!<table\b).)*?</table>", html):
        page = Tables()
        page.feed(part)
        for _, rows in page.tables:
            if heading not in rows:
                continue
            start = rows.index(heading)
            if rows[start + 1] != labels:
                raise ValueError("wrong new-home basis")
            body = rows[start + 2 :]
            if en:
                body = body[1:-1]
                if body and not any(body[-1]):
                    body.pop()
            elif (
                body
                and len(body[-1]) == 1
                and body[-1][0].startswith("*本表所列北京市“新建商品住宅价格指数”")
            ):
                body.pop()
            if len(body) != 35:
                raise ValueError("incomplete commercial price table")
            found.append(select(body, en))
    if m in GAPS and i == 1 and not found:
        return []
    if not found or any(x != found[0] for x in found):
        raise ValueError(f"unverified table {m}/{i}")
    return found[0]


def rebuild(folder: Path) -> str:
    _verified(PROTOCOL, PROTOCOL_SHA)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(HEADER)
    for s in manifest():
        m = s["observation_month"]
        pages = []
        for i, e in enumerate(s["evidence"], 1):
            raw = _verified(folder / f"{m}-{i}.html", e["sha256"])
            meta = {
                "source_url": e["url"],
                "final": e["resolved_url"],
                "retrieved_at": e["retrieved_at"],
            }
            pages.append((meta, raw))
        if extract(m, pages) != s:
            raise ValueError("changed original bulletin")
        if m in GAPS:
            if len(pages) != 2 or parse(m, 1, pages[1][1]):
                raise ValueError("review missing source")
            continue
        copies = [parse(m, i, b) for i, (_, b) in enumerate(pages)]
        if copies[0] != copies[-1]:
            raise ValueError("copies disagree")
        writer.writerow([*metadata(s), *copies[0]])
    return buf.getvalue()


def decode(raw: bytes) -> dict:
    reader = csv.reader(io.StringIO(raw.decode("utf-8")), strict=True)
    if next(reader, None) != HEADER:
        raise ValueError("unexpected new-home header")
    data = {}
    for row, s in zip(
        reader,
        (s for s in manifest() if s["observation_month"] not in GAPS),
        strict=True,
    ):
        if row[:5] != metadata(s) or not all(
            re.fullmatch(r"[1-9]\d{2,3}", v) for v in row[5:]
        ):
            raise ValueError("changed new-home evidence")
        data[row[0]] = (row[1], dict(zip(CITIES, map(int, row[5:]), strict=True)))
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--copies", type=Path, required=True)
    if rebuild(parser.parse_args().copies).encode() != CSV.read_bytes():
        raise ValueError("new-home series differs")
    print("verified commercial new-home monthly indices", len(CITIES) * 17)
