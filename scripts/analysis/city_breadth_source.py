"""Extract only four training cities' size indices from byte-matched official bulletins."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.city_reference import Tables
from src.analysis.six_month.contracts import TRAIN_CITIES

from .market_release_2026 import BEIJING, OFFICIAL_PAGE
from .run_city_regime import _verified

PREVIOUS = OUTPUT_ROOT / "city-direction-20261212-v1.json"
PREVIOUS_SHA = "b91b53c8d4f1e8aeecbcf1ba4c58fa2c094b06b1d60c3c4eba070b7fad1231bd"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_BREADTH_PROTOCOL_20261212.md"
PROTOCOL_SHA = "1878507c9841ae6475f9d9f16233e8b0da6099bef7a32ec4f4f072bd0209022d"
BANDS = ("90m2及以下", "90-144m2", "144m2以上")
TITLE = re.compile(
    r"表4：([0-9]{4})年([0-9]{1,2})月70个大中城市二手住宅销售价格分类指数（([一二])）$"
)


def _stride(rows: list[list[str]]) -> int:
    if len(rows) < 4 or rows[0] != ["城市", *BANDS]:
        raise ValueError("unexpected resale size groups")
    names, units = rows[1:3]
    if names == ["环比", "同比"] * 3 and units == ["上月=100", "上年同月=100"] * 3:
        return 2
    if len(names) == len(units) == 9:
        suffix = (names[2], units[2])
        fixed = suffix in (("定基", "2015年=100"), ("定基", "2020年=100"))
        average = (
            re.fullmatch(r"1-([2-9]|1[012])月平均", suffix[0])
            and suffix[1] == "上年同期=100"
        )
        if (
            (fixed or average or suffix == ("累计", "上年同期=100"))
            and names == ["环比", "同比", names[2]] * 3
            and units == ["上月=100", "上年同月=100", units[2]] * 3
        ):
            return 3
    raise ValueError("unverified size column labels or units")


def extract(raw: bytes, ref: dict) -> dict:
    month = ref["observation_month"]
    if (
        not OFFICIAL_PAGE.fullmatch(ref["source_url"])
        or sha256(raw).hexdigest() != ref["snapshot_sha256"]
    ):
        raise ValueError(f"{month}: not the pinned NBS page")
    parser = Tables()
    parser.feed(raw.decode("utf-8-sig"))
    parser.close()
    found: dict[str, dict[str, float]] = {k: {} for k in BANDS}
    parts: dict[str, list[list[str]]] = {}
    for context, rows in parser.tables:
        title = TITLE.search(context)
        if title is None:
            continue
        year, mon, section = title.groups()
        if f"{year}-{int(mon):02d}" != month:
            raise ValueError(f"{month}: ambiguous table period or part")
        # Desktop and compact page sections may repeat the exact same table.
        if section in parts:
            if parts[section] != rows:
                raise ValueError(f"{month}: conflicting copies of the same table")
            continue
        parts[section] = rows
        stride = _stride(rows)
        for row in rows[3:]:
            if not row or row[0] not in TRAIN_CITIES:
                continue
            city = row[0]
            if len(row) != 1 + 3 * stride or city in found[BANDS[0]]:
                raise ValueError(
                    f"{month}: unexpected row width or duplicate training city"
                )
            for i, key in enumerate(BANDS):
                token = row[1 + stride * i]
                if (
                    not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]+)?", token)
                    or float(token) <= 0
                ):
                    raise ValueError(f"{month}: invalid monthly size index")
                found[key][city] = float(token)
    if set(parts) != {"一", "二"} or any(
        set(v) != set(TRAIN_CITIES) for v in found.values()
    ):
        raise ValueError(f"{month}: missing resale size table or training city")
    return found


def collect(ref: dict, cache: Path | None) -> dict:
    month = ref["observation_month"]
    url = ref["source_url"]
    if not OFFICIAL_PAGE.fullmatch(url):
        raise ValueError("expected an official NBS URL")
    if cache is None:
        with urlopen(url, timeout=45) as response:
            if response.url != url:
                raise ValueError("unexpected bulletin redirect")
            raw = response.read(5_000_001)
    else:
        path = cache / f"{month}.html"
        if path.resolve().parent != cache.resolve():
            raise ValueError("cache entry outside cache")
        with path.open("rb") as cached:
            raw = cached.read(5_000_001)
    if len(raw) > 5_000_000:
        raise ValueError("oversized bulletin")
    indices = extract(raw, ref)
    return {
        "observation_month": month,
        "source_url": url,
        "snapshot_sha256": ref["snapshot_sha256"],
        "published_at": ref["published_at"],
        # The new fields are not backdated to the earlier whole-city extraction.
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "basis": "previous_month_equals_100",
        "bands": indices,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    output = safe_output(args.output)
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(PREVIOUS, PREVIOUS_SHA))
    sources = [
        collect(s, args.cache)
        for s in prior["sources"]
        if s["observation_month"] >= "2019-12"
    ]
    result = {
        "kind": "training_cities_only_resale_size_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "previous_sha256": PREVIOUS_SHA,
        "extractor_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "historical_vintage_verified": False,
        "sources": sources,
    }
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with output.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(output, len(sources), sha256(text.encode()).hexdigest())


if __name__ == "__main__":
    main()
