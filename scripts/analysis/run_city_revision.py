"""One-shot research update. Never replace the original or infer unpublished data."""

from __future__ import annotations

import argparse
import json
import re
import ssl
import sys
from collections.abc import Callable
from datetime import date, datetime
from functools import partial
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from typing import TypeVar
from urllib.error import URLError
from urllib.parse import urljoin
from urllib.request import urlopen

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_breadth import forecasts
from .city_breadth_source import PREVIOUS, PREVIOUS_SHA
from .city_direction import records
from .city_precision import calls, forward
from .market_release_2026 import BEIJING, OFFICIAL_PAGE, decode_releases, fetch_snapshot
from .run_city_pivot import pivot
from .run_city_regime import _verified

INITIAL = OUTPUT_ROOT / "city-precision-20261212-v1.json"
INITIAL_SHA = "b228662a8f87d3dd66d643998787d081549dcd3a5c9e4658c6f26824efa07bf1"
SOURCE_CODE = {
    "scripts/analysis/run_city_pivot.py": "1fd8466db73d2d0eb76bd5defaab076569197bb18dd3f2478dbd39dea8951102",
    "scripts/analysis/market_release_2026.py": "d94f6041dea161cd710fdf42b0cee6ed5d9e90ea3e270a942c15052d1f6177b0",
    "src/analysis/six_month/city_reference.py": "ebfb30370ba368380d87429d05ea55a1f7e11aa9c1e5adee07ef9037f87f3ff0",
}
INDEX = "https://www.stats.gov.cn/sj/zxfb/"
TITLE = re.compile(
    r"(20[0-9]{2})年([1-9]|1[012])月份70个大中城市商品住宅销售价格变动情况"
)
LINK = re.compile(r"\./([0-9]{6})/t([0-9]{8})_[0-9]+\.html")
T = TypeVar("T")


def _read_once_more(read: Callable[[], T]) -> T:
    """Retry only a transient transport failure of an idempotent public GET."""
    try:
        return read()
    except (URLError, TimeoutError, ConnectionError, ssl.SSLEOFError) as exc:
        cause = exc.reason if isinstance(exc, URLError) else exc
        if not isinstance(cause, (TimeoutError, ConnectionError, ssl.SSLEOFError)):
            raise
        print(f"NBS GET: {type(cause).__name__}; retrying once", file=sys.stderr)
    return read()


class Listing(HTMLParser):
    """Use the full headline, not a possibly truncated mobile caption."""

    def __init__(self) -> None:
        super().__init__()
        self.links: dict[str, set[str]] = {}
        self.latest: date | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        data = dict(attrs)
        title = TITLE.fullmatch((data.get("title") or "").strip())
        href = data.get("href") or ""
        match = LINK.fullmatch(href)
        if not match:
            if title:
                raise ValueError("unverified NBS index link")
            return
        day = date.fromisoformat(match[2])
        if match[1] != day.strftime("%Y%m"):
            raise ValueError("unexpected bulletin path")
        if not self.latest or day > self.latest:
            self.latest = day
        if title:
            month = f"{title[1]}-{int(title[2]):02d}"
            self.links.setdefault(month, set()).add(urljoin(INDEX, href))


def read_index(url: str) -> bytes:
    with urlopen(url, timeout=45) as response:
        if response.url != url:
            raise ValueError("unexpected NBS directory redirect")
        raw = response.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("oversized NBS directory")
    return raw


def discover(month: date, previous_url: str) -> tuple[str | None, list[dict]]:
    """Scan from the current page through the previously verified bulletin."""
    anchor = str(add_months(month, -1))[:7]
    expected = str(month)[:7]
    evidence = []
    seen: dict[str, set[str]] = {}
    for page in ("", "index_1.html", "index_2.html", "index_3.html"):
        url = INDEX + page
        raw = _read_once_more(partial(read_index, url))
        listing = Listing()
        listing.feed(raw.decode("utf-8-sig"))
        listing.close()
        if not listing.latest:
            raise ValueError("unrecognized NBS directory")
        evidence.append(
            {
                "url": url,
                "sha256": sha256(raw).hexdigest(),
                "retrieved_at": datetime.now(BEIJING).isoformat(),
                "latest_link_day": str(listing.latest),
            }
        )
        for k, links in listing.links.items():
            seen.setdefault(k, set()).update(links)
        if anchor in seen:
            if seen[anchor] != {previous_url} or len(seen.get(expected, set())) > 1:
                raise ValueError("ambiguous monthly bulletin in bounded search")
            return next(iter(seen.get(expected, ())), None), evidence
    raise ValueError("last known NBS bulletin not found; cannot assert pending")


def revise(
    origin: date,
    sources: list[dict],
    original: dict,
    snapshot: dict,
    received: datetime,
) -> dict:
    if received.tzinfo is None:
        raise ValueError("require timezone-aware retrieval")
    at = received.astimezone(BEIJING)
    month = origin.replace(day=1)
    if not origin < at.date() < add_months(month, 1):
        raise ValueError("outside original in-month revision window")
    expected = str(add_months(month, -1))[:7]
    url = snapshot["source_url"]
    if not OFFICIAL_PAGE.fullmatch(url) or url in {
        s.get("source_url") for s in sources
    }:
        raise ValueError("unexpected or reused release URL")
    decode_releases({expected: url}, [snapshot])
    available = datetime.fromisoformat(snapshot["input_available_at"]).astimezone(
        BEIJING
    )
    if available > at or available.date() != at.date():
        raise ValueError("not a fresh retrieval")
    rows = records(sources, origin)
    if forward(rows, origin) != original:
        raise ValueError("initial prediction differs from frozen receipt")
    full = records([*sources, snapshot], at.date())
    replay = forecasts(full, origin, at.date(), "retrieval")
    if not replay or replay["revised_on"] != str(at.date()):
        raise ValueError("no separately visible update")
    refreshed = calls(full, at.date(), "retrieval")
    if (
        refreshed["target_month"] != original["target_month"]
        or refreshed["last_observation"] != expected
    ):
        raise ValueError("revision changed target or observation")
    cities = {}
    for k, c in refreshed["cities"].items():
        old = original["cities"][k]
        base = c["forecast_pct"]["initial"]
        if (
            base != replay["revision"][k]
            or old["forecast_pct"]["initial"] != replay["initial"][k]
        ):
            raise ValueError("mismatched three-month forecast")
        cities[k] = {
            "initial_pct": old["forecast_pct"]["initial"],
            "updated_pct": base,
            "direction_changed": old["forecast_sign"]["initial"]
            != c["forecast_sign"]["initial"],
            "initial_warning": old["warning"],
            "updated_warning": c["warning"],
            "updated_tick_range_pp": c["range_pp"],
            "updated_half_guard_pct": c["forecast_pct"]["half_guard"],
        }
    return {
        "origin": str(origin),
        "revised_at": at.isoformat(),
        "target_month": original["target_month"],
        "wait_days": replay["wait_days"],
        "source": snapshot,
        "cities": cities,
        "accuracy": None,
    }


def shadow_pivot(original: dict, latest: dict, revision: dict | None) -> dict:
    """Apply the frozen resale-only control separately, never over the base call."""
    if latest["observation_month"] != original["last_observation"]:
        raise ValueError("unexpected last initial observation")
    initial = {
        k: pivot(c["forecast_pct"]["initial"], latest["city_indices"][k])
        for k, c in original["cities"].items()
    }
    updated = None
    if revision is not None:
        indices = revision["source"]["city_indices"]
        updated = {
            k: pivot(c["updated_pct"], indices[k])
            for k, c in revision["cities"].items()
        }
    return {
        "study_sha256": "c0970e6fbd09bf38a7063dfec40861cbeef362b76e267c27ca7a42d1e9d7b570",
        "origin": original["origin"],
        "target_month": original["target_month"],
        "initial_pct": initial,
        "updated_pct": updated,
        "accuracy": None,
    }


def probe() -> dict:
    prior = json.loads(_verified(PREVIOUS, PREVIOUS_SHA))
    initial = json.loads(_verified(INITIAL, INITIAL_SHA))
    if initial["previous_sha256"] != PREVIOUS_SHA:
        raise ValueError("initial input lineage changed")
    for name, digest in initial["code_sha256"].items():
        _verified(ROOT / name, digest)
    for name, digest in SOURCE_CODE.items():
        _verified(ROOT / name, digest)
    original = initial["forward"]
    origin = date.fromisoformat(original["origin"])
    rows = prior["sources"]
    if forward(records(rows, origin), origin) != original:
        raise ValueError("cannot reproduce initial forecast")
    wanted = add_months(origin.replace(day=1), -1)
    if (
        not origin
        <= datetime.now(BEIJING).date()
        < add_months(origin.replace(day=1), 1)
    ):
        raise ValueError("missed in-month revision; no backfill")
    url, evidence = discover(wanted, rows[-1]["source_url"])
    revision = None
    if url:
        snapshot = _read_once_more(partial(fetch_snapshot, str(wanted)[:7], url))
        if snapshot["source_url"] != url:
            raise ValueError("unexpected bulletin source")
        revision = revise(origin, rows, original, snapshot, datetime.now(BEIJING))
    return {
        "kind": "city_forward_revision_v1",
        "status": "updated" if revision else "not_found_in_checked_pages",
        "clock": "retrieval",
        "expected_observation": str(wanted)[:7],
        "initial_sha256": INITIAL_SHA,
        "previous_sha256": PREVIOUS_SHA,
        "updater_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "source_code_sha256": SOURCE_CODE,
        "pages": evidence,
        "revision": revision,
        "shadow_pivot": shadow_pivot(original, rows[-1], revision),
        "verified_forecast_accuracy": None,
    }


def record(result: dict) -> Path | None:
    if result["revision"] is None:
        return None
    stamp = result["revision"]["origin"].replace("-", "")
    path = safe_output(str(OUTPUT_ROOT / f"city-forward-{stamp}-revision-v1.json"))
    payload = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(payload)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--record",
        action="store_true",
        help="Save a single verified revision when available",
    )
    args = parser.parse_args()
    result = probe()
    path = record(result) if args.record else None
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    if path:
        print(path, sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
