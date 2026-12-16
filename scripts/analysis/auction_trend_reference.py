"""Fetch one frozen list of official four-city monthly references for 2025 windows."""

from __future__ import annotations

import argparse
import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

from src.analysis.six_month import city_reference
from src.analysis.six_month.__main__ import safe_output
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

# Aug 2024 is the first level. Its return relative to July is not needed.
BASE = date(2024, 8, 1)
PAGES = (
    "202410/t20241018_1957035.html",
    "202411/t20241115_1957419.html",
    "202412/t20241216_1957755.html",
    "202501/t20250117_1958323.html",
    "202502/t20250219_1958761.html",
    "202503/t20250317_1959009.html",
    "202504/t20250416_1959311.html",
    "202505/t20250519_1959852.html",
    "202506/t20250616_1960163.html",
    "202507/t20250715_1960403.html",
    "202508/t20250815_1960781.html",
    "202509/t20250915_1961175.html",
    "202510/t20251020_1961597.html",
    "202511/t20251114_1961850.html",
    "202512/t20251215_1962069.html",
    "202601/t20260119_1962319.html",
)
SOURCES = {
    add_months(BASE, i).isoformat()[:7]: "https://www.stats.gov.cn/sj/zxfb/" + page
    for i, page in enumerate(PAGES, start=1)
}
KIND = "nbs_training_cities_2025_auction_comparator_v1"


def _fetch(month: str) -> dict:
    url = SOURCES[month]
    with urlopen(url, timeout=40) as response:
        if response.url != url:
            raise ValueError(f"unexpected reference redirect for {month}")
        raw = response.read(5_000_001)
    if len(raw) > 5_000_000:
        raise ValueError(f"reference page too large for {month}")
    snapshot = city_reference.parse_snapshot(
        raw, url, datetime.now(timezone.utc).isoformat()
    )
    if snapshot["observation_month"] != month:
        raise ValueError(f"unexpected table 2 observation month for {month}")
    return snapshot


def log_levels(payload: dict) -> dict[str, dict[date, float]]:
    """Require the full, ordered chain. Never carry a price across a missing release."""
    if not isinstance(payload, dict) or payload.get("kind") != KIND:
        raise ValueError("unexpected NBS reference format")
    releases = payload.get("releases")
    if not isinstance(releases, list) or len(releases) != len(SOURCES):
        raise ValueError("incomplete NBS series")
    levels = {city: {BASE: 0.0} for city in TRAIN_CITIES}
    for month, snapshot in zip(SOURCES, releases, strict=True):
        if not isinstance(snapshot, dict) or any(
            snapshot.get(key) != value
            for key, value in {
                "kind": "city_trend_reference_only",
                "observation_month": month,
                "source_url": SOURCES[month],
                "unit": "previous_month_equals_100",
                "geography": "city_urban_districts_not_counties",
                "community_price_labels": [],
                "market_predictions": [],
            }.items()
        ):
            raise ValueError(f"invalid or misplaced NBS release for {month}")
        if (
            snapshot.get("historical_vintage_verified") is not False
            or snapshot.get("training_cities_only") is not True
            or not re.fullmatch("[0-9a-f]{64}", str(snapshot.get("snapshot_sha256")))
        ):
            raise ValueError("invalid NBS provenance")
        published = datetime.fromisoformat(snapshot["published_at"])
        retrieved = datetime.fromisoformat(snapshot["retrieved_at"])
        if (
            published.tzinfo is None
            or retrieved.tzinfo is None
            or published > retrieved
            or published.strftime("%Y-%m") <= month
            or snapshot.get("input_available_at") != snapshot["retrieved_at"]
        ):
            raise ValueError("invalid NBS release times")
        indices = snapshot.get("city_indices")
        if not isinstance(indices, dict) or set(indices) != set(TRAIN_CITIES):
            raise ValueError("expected exactly four training cities")
        stamp = date.fromisoformat(month + "-01")
        for city, value in indices.items():
            if (
                type(value) not in (int, float)
                or not math.isfinite(value)
                or value <= 0
            ):
                raise ValueError("invalid NBS monthly relative")
            levels[city][stamp] = levels[city][add_months(stamp, -1)] + math.log(
                value / 100
            )
    return levels


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    target = safe_output(parser.parse_args().output)
    with ThreadPoolExecutor(max_workers=4) as pool:
        releases = list(pool.map(_fetch, SOURCES))
    report = {
        "kind": KIND,
        "releases": releases,
        "fetcher_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "parser_sha256": sha256(Path(city_reference.__file__).read_bytes()).hexdigest(),
    }
    log_levels(report)
    with target.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(report, out, ensure_ascii=False, allow_nan=False, indent=2)
        out.write("\n")
    print(KIND, len(releases), target)


if __name__ == "__main__":
    main()
