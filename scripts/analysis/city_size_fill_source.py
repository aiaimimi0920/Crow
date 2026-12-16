"""Recover six missing resale size tables from byte-pinned 2017 bulletins."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.city_reference import Tables
from src.analysis.six_month.contracts import TRAIN_CITIES

from .city_breadth_source import BANDS, PREVIOUS, PREVIOUS_SHA
from .city_bridge_source import _read
from .market_release_2026 import BEIJING
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_SIZE_FILL_PROTOCOL_20261212.md"
PROTOCOL_SHA = "9cfca8cffb1ed54c21e186497469a30a09f69a2a404c636f78721de21bb4d847"
FILES = {
    "2017-02": ("feb_m", "jjmm"),
    "2017-03": ("mar_f", "mar_s"),
    "2017-04": ("apr_m", "apr_c"),
    "2017-05": ("2017-05",),
    "2017-06": ("2017-06",),
    "2017-07": ("jul_f", "jul_m"),
}
FEB = {
    "url": "https://news.jjmmw.com/detail/1296629/",
    "sha256": "3db5004959eecbd9a2c98e57dd51b79d45ab5cf783deb6de5bffc90fb46f774b",
    "public_by_day": "2017-03-18",
}
EN = {"2017-05": "May", "2017-06": "June"}
EN_TITLE = "PriceIndicesofSecond-HandResidentialBuildingsbyFloorSpacein70LargeandMedium-SizedCities"


def body(page: Tables, month: str, day: str) -> list[list[str]]:
    if month in EN:
        markers = (
            f"SalesPricesofResidentialBuildingsin70MediumandLarge-sizedCitiesin{EN[month]}2017",
            f"NationalBureauofStatisticsofChina{day}",
            "ChainIndex:previousmonth=100",
        )
        if not all(token in page.text for token in markers):
            raise ValueError("unverified English bulletin date or unit")
        header = [
            [EN_TITLE],
            ["TableVI"],
            ["Cities", "90m2andBelow", "90-144m2", "Above144m2"],
            ["M/M", "Y/Y", "FixedBase"] * 3,
            [""] * 10,
        ]
    else:
        cn = day.replace("-", "年", 1).replace("-", "月") + "日"
        if not any(token in page.text for token in (day, cn, day.replace("-", "."))):
            raise ValueError("unverified Chinese release date")
        header = [
            [f"表6：2017年{int(month[-2:])}月70个大中城市二手住宅分类价格指数"],
            ["城市", *BANDS],
            ["环比", "同比", "定基"] * 3,
            ["上月=100", "上年同月=100", "2015年=100"] * 3,
        ]
    tables = [r for _, r in page.tables if r and r[0] == header[0]]
    if len(tables) != 1 or tables[0][: len(header)] != header:
        raise ValueError("missing, ambiguous or changed size table")
    rows = tables[0][len(header) :]
    if month in EN:
        if not rows or rows[-1] != [""] * 10:
            raise ValueError("unexpected English trailer")
        rows = rows[:-1]
    if len(rows) != 70 or any(len(row) != 10 for row in rows):
        raise ValueError("incomplete size table")
    return rows


def decode(raw: bytes, month: str, name: str, evidence: dict) -> dict:
    if name not in FILES[month] or sha256(raw).hexdigest() != evidence["sha256"]:
        raise ValueError("unmatched bulletin bytes")
    page = Tables()
    encoding = "gb18030" if name in ("feb_m", "apr_m", "apr_c") else "utf-8-sig"
    page.feed(raw.decode(encoding))
    page.close()
    if (
        name == "jjmm"
        and "发布时间：[2017-03-1809:31]来源：金融界网站" not in page.text
    ):
        raise ValueError("unverified February reprint")
    rows = body(page, month, evidence["public_by_day"])
    labels = ("Beijing", "Wuhan", "Wenzhou", "Yichang") if month in EN else TRAIN_CITIES
    out: dict[str, dict[str, float]] = {k: {} for k in BANDS}
    for i, key, label in zip((0, 20, 45, 56), TRAIN_CITIES, labels, strict=True):
        if rows[i][0] != label or sum(r[0] == label for r in rows) != 1:
            raise ValueError("missing or ambiguous city")
        for band, token in zip(BANDS, rows[i][1::3], strict=True):
            if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]+)?", token) or float(token) <= 0:
                raise ValueError("invalid monthly index")
            out[band][key] = float(token)
    return out


def collect(s: dict, cache: Path, february: Path) -> dict:
    month = s["observation_month"]
    evidence = list(s["evidence"])
    if month == "2017-02":
        evidence[1] = FEB.copy()
    if max(e["public_by_day"] for e in evidence) != s["public_by_day"]:
        raise ValueError("premature public date")
    copies = []
    for name, e in zip(FILES[month], evidence, strict=True):
        folder = february if name == "jjmm" else cache
        raw = _read(e["url"], folder, name + ".html")
        copies.append(decode(raw, month, name, e))
        if name == "jjmm":
            e["verified_from_cache_at"] = datetime.now(BEIJING).isoformat()
    if copies[0] != copies[-1]:
        raise ValueError("size reprints disagree")
    return {
        "observation_month": month,
        "public_by_day": s["public_by_day"],
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "evidence": evidence,
        "bands": copies[0],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--february", required=True, type=Path)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(PREVIOUS, PREVIOUS_SHA))
    sources = [
        collect(s, args.cache, args.february)
        for s in prior["sources"]
        if s["observation_month"] in FILES
    ]
    if tuple(s["observation_month"] for s in sources) != tuple(FILES):
        raise ValueError("expected six consecutive months")
    result = {
        "kind": "four_city_resale_sizes_2017_fill_v1",
        "basis": "previous_month_equals_100",
        "protocol_sha256": PROTOCOL_SHA,
        "previous_sha256": PREVIOUS_SHA,
        "extractor_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "historical_vintage_verified": False,
        "sources": sources,
    }
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(path, len(sources), sha256(text.encode()).hexdigest())


if __name__ == "__main__":
    main()
