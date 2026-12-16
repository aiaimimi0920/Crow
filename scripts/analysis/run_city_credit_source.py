"""Collect an official directory-bounded credit panel; do not backdate the extraction."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from . import city_credit_source as src
from .market_release_2026 import BEIJING
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CREDIT_PROTOCOL_20261212.md"
PROTOCOL_SHA = "b602ff8766b5e780d502a8ab9442d615b7f82a999894f153b362353d564ee7e0"
MONTHS = tuple(str(add_months(date(2010, 1, 1), i))[:7] for i in range(202))


def read(cache: Path | None, name: str, url: str) -> bytes:
    if cache is None:
        with urlopen(url, timeout=45) as r:
            if r.url != url:
                raise ValueError("unexpected PBC redirect")
            raw = r.read(3_000_001)
    else:
        f = cache / name
        meta_path = cache / (name + ".meta")
        if any(p.resolve().parent != cache.resolve() for p in (f, meta_path)):
            raise ValueError("outside PBC cache")
        with f.open("rb") as stream:
            raw = stream.read(3_000_001)
        meta = json.loads(meta_path.read_bytes())
        if meta["url"] != url or meta["sha256"] != sha256(raw).hexdigest():
            raise ValueError("cache metadata changed")
    if len(raw) > 3_000_000:
        raise ValueError("oversized PBC document")
    return raw


def collect(cache: Path | None) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    links: dict[str, str] = {}
    pages = []
    for i in range(1, 39):
        url = src.ROOT + ("index.html" if i == 1 else f"11871-{i}.html")
        raw = read(cache, f"idx{i}.html", url)
        pages.append({"url": url, "sha256": sha256(raw).hexdigest()})
        for k, v in src.directory(raw).items():
            if k not in MONTHS:
                continue
            if k in links:
                raise ValueError(f"{k}: repeated index month")
            links[k] = v
        if MONTHS[0] in links:
            break
    if "2025-01" not in links:
        links["2025-01"] = src.EXTRA
    if set(links) != set(MONTHS) or len(set(links.values())) != len(MONTHS):
        raise ValueError("incomplete or duplicated PBC directory")

    def get(month: str) -> dict:
        page = read(cache, month + ".html", links[month])
        pdf = read(cache, "2011-05.pdf", src.PDF_URL) if month == "2011-05" else None
        row = src.extract(page, month, pdf)
        now = datetime.now(BEIJING)
        if datetime.fromisoformat(row["published_at"]) > now:
            raise ValueError("future PBC release")
        return {
            **row,
            "source_url": links[month],
            "input_available_at": now.isoformat(),
        }

    with ThreadPoolExecutor(max_workers=3) as pool:
        reports = list(pool.map(get, MONTHS))
    return {
        "kind": "pbc_national_household_medium_long_rmb_flow_v1",
        "historical_vintage_verified": False,
        "protocol_sha256": PROTOCOL_SHA,
        "extractor_sha256": sha256(Path(src.__file__).read_bytes()).hexdigest(),
        "collector_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "unit": "CNY_100_million",
        "pages": pages,
        "sources": reports,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--output", required=True)
    opt = parser.parse_args()
    target = safe_output(opt.output)
    result = collect(opt.cache)
    payload = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with target.open("x", encoding="utf-8", newline="\n") as out:
        out.write(payload)
    print(target, len(result["sources"]), sha256(payload.encode()).hexdigest())


if __name__ == "__main__":
    main()
