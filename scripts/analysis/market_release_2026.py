"""Freeze Jan-Oct 2026 NBS table 2 for forward scenarios, not historical vintages."""

from __future__ import annotations

import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

from src.analysis.six_month import city_reference
from src.analysis.six_month.__main__ import safe_output
from src.analysis.six_month.contracts import add_months

from .city_market import Release

BEIJING = timezone(timedelta(hours=8))
PAGES = (
    "202602/t20260213_1962617.html",
    "202603/t20260316_1962774.html",
    "202604/t20260416_1963320.html",
    "202605/t20260518_1963715.html",
    "202606/t20260616_1963946.html",
    "202607/t20260715_1964115.html",
    "202608/t20260817_1965050.html",
    "202609/t20260915_1965304.html",
    "202610/t20261019_1965609.html",
    "202611/t20261116_1965836.html",
)
SOURCES = {
    f"2026-{i:02}": "https://www.stats.gov.cn/sj/zxfb/" + path
    for i, path in enumerate(PAGES, 1)
}
KIND = "nbs_training_cities_202601_202610_v1"
OFFICIAL_PAGE = re.compile(
    r"https://www\.stats\.gov\.cn/sj/(?:zxfb|zxfbhjd)/[0-9]{6}/t[0-9]{8}_[0-9]+\.html"
)


def _fetch(month: str) -> dict:
    return fetch_snapshot(month, SOURCES[month])


def fetch_snapshot(month: str, url: str) -> dict:
    if not OFFICIAL_PAGE.fullmatch(url):
        raise ValueError("expected an official NBS monthly page")
    with urlopen(url, timeout=40) as response:
        if response.url != url:
            raise ValueError(f"unexpected redirect for {month}")
        raw = response.read(5_000_001)
    if len(raw) > 5_000_000:
        raise ValueError(f"oversized NBS page for {month}")
    if b"Please enable JavaScript and refresh the page" in raw:
        raise ValueError(
            f"NBS returned a JavaScript notice instead of the {month} bulletin"
        )
    return city_reference.parse_snapshot(raw, url, datetime.now(BEIJING).isoformat())


def unpack(payload: dict, following: tuple[dict, ...] = ()) -> list[Release]:
    """Append consecutive, separately preserved monthly snapshots without revising history."""
    if not isinstance(payload, dict) or payload.get("kind") != KIND:
        raise ValueError("unexpected NBS input")
    snapshots = payload.get("releases")
    if not isinstance(snapshots, list) or len(snapshots) != len(SOURCES):
        raise ValueError("expected ten NBS releases")
    sources = dict(SOURCES)
    last = date.fromisoformat(next(reversed(SOURCES)) + "-01")
    for i, extra in enumerate(following, start=1):
        url = extra.get("source_url") if isinstance(extra, dict) else None
        if (
            not isinstance(url, str)
            or not OFFICIAL_PAGE.fullmatch(url)
            or url in sources.values()
        ):
            raise ValueError("expected a distinct official NBS monthly page")
        sources[add_months(last, i).strftime("%Y-%m")] = url
    return decode_releases(sources, [*snapshots, *following])


def decode_releases(sources: dict[str, str], snapshots: list[dict]) -> list[Release]:
    """Validate a predeclared sequence without substituting publication for retrieval."""
    rows = []
    for month, snapshot in zip(sources, snapshots, strict=True):
        if not isinstance(snapshot, dict) or any(
            snapshot.get(key) != value
            for key, value in {
                "kind": "city_trend_reference_only",
                "observation_month": month,
                "source_url": sources[month],
                "unit": "previous_month_equals_100",
                "geography": "city_urban_districts_not_counties",
                "community_price_labels": [],
                "market_predictions": [],
            }.items()
        ):
            raise ValueError(f"invalid city reference for {month}")
        if not all(
            isinstance(snapshot.get(key), str)
            for key in ("published_at", "retrieved_at", "snapshot_sha256")
        ):
            raise ValueError(f"missing NBS provenance for {month}")
        published = datetime.fromisoformat(snapshot["published_at"])
        retrieved = datetime.fromisoformat(snapshot["retrieved_at"])
        stamp = date.fromisoformat(month + "-01")
        if (
            snapshot.get("training_cities_only") is not True
            or snapshot.get("historical_vintage_verified") is not False
            or not re.fullmatch("[0-9a-f]{64}", snapshot["snapshot_sha256"])
            or published.tzinfo is None
            or retrieved.tzinfo is None
            or published > retrieved
            or published.astimezone(BEIJING).strftime("%Y-%m") <= month
            or snapshot.get("input_available_at") != snapshot["retrieved_at"]
            or not isinstance(snapshot.get("city_indices"), dict)
        ):
            raise ValueError(f"invalid NBS provenance for {month}")
        rows.append(
            Release(
                stamp,
                retrieved.astimezone(BEIJING).date(),
                snapshot["city_indices"],
                False,
            )
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    target = safe_output(parser.parse_args().output)
    with ThreadPoolExecutor(max_workers=4) as pool:
        snapshots = list(pool.map(_fetch, SOURCES))
    report = {
        "kind": KIND,
        "releases": snapshots,
        "fetcher_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "parser_sha256": sha256(Path(city_reference.__file__).read_bytes()).hexdigest(),
    }
    releases = unpack(report)
    with target.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(report, out, ensure_ascii=False, indent=2, allow_nan=False)
        out.write("\n")
    print(KIND, max(r.available for r in releases), target)


if __name__ == "__main__":
    main()
