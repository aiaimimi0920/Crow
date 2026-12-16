"""Pinned 70-city *commercial* new-home index; only the four research cities."""

from __future__ import annotations

import argparse
import json
import re
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.city_reference import Tables, validate_header
from src.analysis.six_month.contracts import TRAIN_CITIES

from .city_breadth_source import PREVIOUS, PREVIOUS_SHA
from .city_precision_source import ENGLISH, NAMES
from .market_release_2026 import BEIJING
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CONFIRM_PROTOCOL_20261212.md"
PROTOCOL_SHA = "a5745d2c3b7e6d3811cde1414c6d19440e6e6ec8067b5e0075498a0187c82319"
TERM = re.compile(
    r"表[123][：:]([0-9]{4})年([0-9]{1,2})月70个大中城市新建商品住宅(?:销售)?价格指数$"
)
COMMERCIAL = "PriceIndicesofNewlyConstructedCommercialResidentialBuildings"
COMMERCIAL_NAMES = {**NAMES, "Beijing*": "北京"}
PERIODS = (("2013-07", "2017-01"), ("2017-08", "2026-10"))


def _header(
    page: Tables, month: str, ctx: str, rows: list[list[str]]
) -> tuple[int, int] | None:
    if month in ENGLISH:
        if len(rows) < 3 or COMMERCIAL not in rows[2]:
            return None
        titles = [
            [
                "SalesPriceIndicesof"
                + word
                + "ResidentialBuildingsin70LargeandMedium-SizedCities"
            ]
            for word in ("", "Commercial")
        ]
        if (
            rows[0] not in titles
            or rows[1] != ["TableII" if month < "2016-09" else "TableIII"]
            or rows[2] != ["Cities", COMMERCIAL] * 2
            or rows[3:5] != [["M/M", "Y/Y", "FixedBase"] * 2, [""] * 8]
            or "Citiesin" + ENGLISH[month] not in page.text
            or "ChainIndex:previousmonth=100" not in page.text
        ):
            raise ValueError("unexpected English commercial table")
        return 5, 4
    inline = int(len(rows[0]) == 1 and rows[0][0].startswith("表"))
    title = TERM.search(rows[0][0] if inline else ctx)
    if not title:
        return None
    if f"{title[1]}-{int(title[2]):02d}" != month:
        raise ValueError("commercial index month mismatch")
    headers = rows[inline:]
    if month >= "2018-01":
        stride = validate_header(headers[:2])
        return inline + 2, stride
    if headers[:2] != [
        ["城市", "新建商品住宅价格指数"] * 2,
        ["环比", "同比", "定基"] * 2,
    ]:
        raise ValueError("unexpected commercial panel layout")
    if month < "2013-10":
        if "环比以上月价格为100" not in page.text:
            raise ValueError("missing commercial basis")
        return inline + 2, 4
    base = "2010年=100" if month < "2016-01" else "2015年=100"
    if len(headers) < 3 or headers[2] not in (
        ["上月=100", year, base] * 2 for year in ("去年同月=100", "上年同月=100")
    ):
        raise ValueError("unexpected commercial basis")
    return inline + 3, 4


def extract(raw: bytes, month: str, digest: str) -> dict[str, float]:
    if sha256(raw).hexdigest() != digest:
        raise ValueError("changed official bulletin")
    page = Tables()
    page.feed(raw.decode("utf-8-sig"))
    page.close()
    values: dict[str, float] = {}
    previous = None
    for ctx, rows in page.tables:
        if not rows:
            continue
        layout = _header(page, month, ctx, rows)
        if not layout:
            continue
        if previous is not None:
            if previous != rows:
                raise ValueError("conflicting commercial tables")
            continue
        previous = rows
        start, stride = layout
        for row in rows[start:]:
            for pos, cell in enumerate(row):
                city = COMMERCIAL_NAMES.get(cell) if month in ENGLISH else cell
                if city is None or city not in TRAIN_CITIES:
                    continue
                if pos not in (0, stride) or len(row) != 2 * stride or city in values:
                    raise ValueError("invalid or duplicate commercial row")
                token = row[pos + 1]
                if (
                    not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]+)?", token)
                    or not float(token) > 0
                ):
                    raise ValueError("invalid monthly commercial index")
                values[city] = float(token)
    if set(values) != set(TRAIN_CITIES):
        raise ValueError(f"{month}: missing commercial table or cities")
    return values


def collect(job: tuple[dict, Path | None]) -> dict:
    source, cache = job
    month = source["observation_month"]
    if source.get("kind") == "nbs_direct":
        ref = source["evidence"][0]
        url, digest = ref["url"], ref["sha256"]
    else:
        url, digest = source["source_url"], source["snapshot_sha256"]
    if not url.startswith("https://www.stats.gov.cn/"):
        raise ValueError("unverified NBS page")
    if cache is None:
        with urlopen(url, timeout=60) as response:
            if response.url != url:
                raise ValueError("unexpected redirect")
            data = response.read(5_000_001)
    else:
        path = cache / (month + ".html")
        if path.resolve().parent != cache.resolve():
            raise ValueError("outside cache")
        with path.open("rb") as f:
            data = f.read(5_000_001)
    if len(data) > 5_000_000:
        raise ValueError("oversized NBS bulletin")
    values = extract(data, month, digest)
    day = (
        source.get("public_by_day")
        or datetime.fromisoformat(source["published_at"])
        .astimezone(BEIJING)
        .date()
        .isoformat()
    )
    return {
        "observation_month": month,
        "source_url": url,
        "snapshot_sha256": digest,
        "city_indices": values,
        "public_by_day": day,
        "input_available_at": datetime.now(BEIJING).isoformat(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--early-cache", type=Path)
    parser.add_argument("--recent-cache", type=Path)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(PREVIOUS, PREVIOUS_SHA))
    jobs = [
        (
            s,
            args.early_cache
            if s["observation_month"] < "2019-12"
            else args.recent_cache,
        )
        for s in prior["sources"]
        if any(a <= s["observation_month"] <= b for a, b in PERIODS)
    ]
    with ProcessPoolExecutor(max_workers=4) as pool:
        sources = list(pool.map(collect, jobs))
    result = {
        "kind": "nbs_commercial_new_homes_four_cities_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "previous_sha256": PREVIOUS_SHA,
        "extractor_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "basis": "previous_month_equals_100",
        "historical_vintage_verified": False,
        "sources": sources,
    }
    payload = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(payload)
    print(path, len(sources), sha256(payload.encode()).hexdigest())


if __name__ == "__main__":
    main()
