"""Read early NBS resale size panels from the existing pinned four-city source list."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.city_reference import Tables
from src.analysis.six_month.contracts import TRAIN_CITIES

from .city_breadth_source import BANDS, PREVIOUS, PREVIOUS_SHA
from .market_release_2026 import BEIJING
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PRECISION_PROTOCOL_20261212.md"
PROTOCOL_SHA = "381ab2453e13103b8677ad1ed7cde59d8f077e48eccee6273d71787749eb2a1f"
PERIODS = (("2013-07", "2017-01"), ("2017-08", "2019-11"))
ENGLISH = {
    "2015-09": "September2015",
    "2016-08": "August2016",
    "2016-12": "December2016",
    "2017-01": "January2017",
    "2017-10": "October2017",
}
NAMES = {"Wuhan": "武汉", "Wenzhou": "温州", "Beijing": "北京", "Yichang": "宜昌"}
CN_TITLE = re.compile(
    r"表[456]：([0-9]{4})年([0-9]{1,2})月70个大中城市二手住宅(?:分类价格指数|销售价格分类指数)(?:（([一二])）)?$"
)
EN_TITLE = "PriceIndicesofSecond-HandResidentialBuildingsbyFloorSpacein70LargeandMedium-SizedCities"


def _english(t: Tables, month: str, rows: list[list[str]]) -> list[list[str]]:
    if (
        "Citiesin" + ENGLISH[month] not in t.text
        or "ChainIndex:previousmonth=100" not in t.text
    ):
        raise ValueError(f"{month}: unverified English month or unit")
    expected = [
        [EN_TITLE],
        ["TableV" if month < "2016-09" else "TableVI"],
        ["Cities", "90m2andBelow", "90-144m2", "Above144m2"],
        ["M/M", "Y/Y", "FixedBase"] * 3,
        [""] * 10,
    ]
    if rows[:5] != expected:
        raise ValueError(f"{month}: unexpected English size columns")
    return rows[5:]


def _chinese(t: Tables, month: str, rows: list[list[str]]) -> list[list[str]]:
    if rows[:2] != [["城市", *BANDS], ["环比", "同比", "定基"] * 3]:
        raise ValueError(f"{month}: unexpected Chinese size columns")
    if month <= "2013-09":
        if "环比以上月价格为100" not in t.text or rows[2][0] != "北京":
            raise ValueError(f"{month}: missing monthly price basis")
        return rows[2:]
    base = "2010年=100" if month < "2016-01" else "2015年=100"
    if rows[2] not in (
        ["上月=100", "上年同月=100", base] * 3,
        ["上月=100", "去年同月=100", base] * 3,
    ):
        raise ValueError(f"{month}: unexpected monthly price basis")
    return rows[3:]


def extract(raw: bytes, month: str, digest: str) -> dict:
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f"{month}: changed bulletin")
    page = Tables()
    page.feed(raw.decode("utf-8-sig"))
    page.close()
    parts: dict[str, list[list[str]]] = {}
    result: dict[str, dict[str, float]] = {k: {} for k in BANDS}
    for ctx, rows in page.tables:
        if not rows:
            continue
        if month in ENGLISH:
            if rows[0] != [EN_TITLE]:
                continue
            data = _english(page, month, rows)
            key = "whole"
        else:
            inline = len(rows[0]) == 1 and rows[0][0].startswith("表")
            heading = CN_TITLE.search(rows[0][0] if inline else ctx)
            if heading is None:
                continue
            if f"{heading[1]}-{int(heading[2]):02d}" != month:
                raise ValueError(f"{month}: mismatch in table month")
            key = heading[3] or "whole"
            data = _chinese(page, month, rows[int(inline) :])
        if key in parts:
            if parts[key] != rows:
                raise ValueError(f"{month}: conflicting copies")
            continue
        parts[key] = rows
        for row in data:
            if not row:
                continue
            city = NAMES.get(row[0]) if month in ENGLISH else row[0]
            if city is None or city not in TRAIN_CITIES:
                continue
            if len(row) != 10 or city in result[BANDS[0]]:
                raise ValueError(f"{month}: duplicate city or unexpected row width")
            for band, token in zip(BANDS, row[1::3], strict=True):
                if (
                    not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]+)?", token)
                    or float(token) <= 0
                ):
                    raise ValueError(f"{month}: invalid monthly index")
                result[band][city] = float(token)
    if set(parts) not in ({"whole"}, {"一", "二"}) or any(
        set(v) != set(TRAIN_CITIES) for v in result.values()
    ):
        raise ValueError(f"{month}: incomplete size table")
    return result


def collect(s: dict, cache: Path | None) -> dict:
    month = s["observation_month"]
    if s["kind"] == "nbs_direct":
        evidence = s["evidence"][0]
        url, digest = evidence["url"], evidence["sha256"]
    else:
        url, digest = s["source_url"], s["snapshot_sha256"]
    if not url.startswith("https://www.stats.gov.cn/"):
        raise ValueError("not a pinned official source")
    if cache is None:
        with urlopen(url, timeout=60) as response:
            if response.url != url:
                raise ValueError("unexpected redirect")
            raw = response.read(5_000_001)
    else:
        path = cache / (month + ".html")
        if path.resolve().parent != cache.resolve():
            raise ValueError("outside source cache")
        with path.open("rb") as stream:
            raw = stream.read(5_000_001)
    if len(raw) > 5_000_000:
        raise ValueError("oversized source")
    values = extract(raw, month, digest)
    return {
        "observation_month": month,
        "public_by_day": s["public_by_day"],
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "source_url": url,
        "snapshot_sha256": digest,
        "bands": values,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    target = safe_output(args.output)
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(PREVIOUS, PREVIOUS_SHA))
    sources = [
        collect(s, args.cache)
        for s in prior["sources"]
        if any(lo <= s["observation_month"] <= hi for lo, hi in PERIODS)
    ]
    result = {
        "kind": "early_size_training_cities_only_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "previous_sha256": PREVIOUS_SHA,
        "extractor_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "basis": "previous_month_equals_100",
        "historical_vintage_verified": False,
        "sources": sources,
    }
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with target.open("x", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(target, len(sources), sha256(text.encode()).hexdigest())


if __name__ == "__main__":
    main()
