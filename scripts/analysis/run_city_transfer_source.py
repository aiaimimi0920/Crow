"""Audit the original four columns before exporting a separate public transfer panel."""

from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_breadth_source import BANDS
from .city_transfer_tables import EXTERNAL, GROUPS, market, read_page, sizes
from .market_release_2026 import BEIJING
from .run_city_calibration import INPUTS
from .run_city_regime import _verified
from .run_city_size_fill import FILL

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_TRANSFER_PROTOCOL_20261213.md"
PROTOCOL_SHA = "c79bd1f4daab032d9ae23a4a3f3d827033891612be0bd944509f294e7fffd77a"
PRIOR = OUTPUT_ROOT / "city-recency-20261213-v1.json"
PRIOR_SHA = "f56c689ff9442088eaf39aed575cf05542feac1d9c9803915545d338913fa7bb"
MONTHS = tuple(str(add_months(date(2013, 1, 1), i))[:7] for i in range(166))


def frozen() -> tuple[dict, dict]:
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(PRIOR, PRIOR_SHA))
    for name, digest in prior["code_sha256"].items():
        _verified(ROOT / name, digest)
    paths = {k: INPUTS[k][0] for k in ("primary", "early", "extra", "recent")}
    paths["fill"] = FILL
    data = {
        k: json.loads(_verified(p, prior["inputs"][p.name]))["sources"]
        for k, p in paths.items()
    }
    return prior, data


def pages(s: dict) -> dict[str, str]:
    if "evidence" in s:
        rows = s["evidence"]
        out = {e["sha256"]: e["url"] for e in rows}
        if len(out) != len(rows) or max(e["public_by_day"] for e in rows) != release(s):
            raise ValueError("unmatched release or duplicate copy")
        return out
    return {s["snapshot_sha256"]: s["source_url"]}


def release(s: dict) -> str:
    if "public_by_day" in s:
        return s["public_by_day"]
    return (
        datetime.fromisoformat(s["published_at"]).astimezone(BEIJING).date().isoformat()
    )


def load(cache: Path, relative: str, digest: str):
    if not re.fullmatch(r"(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+\.html", relative):
        raise ValueError("invalid bulletin cache entry")
    path = (cache / relative).resolve()
    if not path.is_relative_to(cache.resolve()) or path.stat().st_size > 5_000_000:
        raise ValueError("bulletin outside cache or too large")
    return read_page(path.read_bytes(), digest)


def verified(values: list[dict], original: dict) -> dict:
    if not values or any(v != values[0] for v in values):
        raise ValueError("reprinted values disagree")
    if {k: values[0][k] for k in TRAIN_CITIES} != original:
        raise ValueError("different original four-city control")
    return {k: values[0][k] for k in EXTERNAL}


def collect(main: dict, band: dict, cache: Path, files: dict) -> dict:
    m = main["observation_month"]
    day = release(main)
    if (
        band["observation_month"] != m
        or day != release(band)
        or date.fromisoformat(day).replace(day=1)
        != add_months(date.fromisoformat(m + "-01"), 1)
    ):
        raise ValueError("market and sizes differ in month or release")
    base, detail = pages(main), pages(band)
    n = 2 if m in ("2013-06", "2017-02", "2017-03", "2017-04", "2017-07") else 1
    if len(base) != n or len(detail) != n:
        raise ValueError("missing official copy or reprint")
    sources = {h: load(cache, files[h], h) for h in {**base, **detail}}
    cities = verified([market(sources[h], m) for h in base], main["city_indices"])
    groups = [sizes(sources[h], m) for h in detail]
    by_size = {b: verified([v[b] for v in groups], band["bands"][b]) for b in BANDS}
    return {
        "observation_month": m,
        "public_by_day": day,
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "market_pages": base,
        "size_pages": detail,
        "city_indices": cities,
        "bands": by_size,
    }


def build(cache_index: Path) -> dict:
    prior, data = frozen()
    main = [s for s in data["primary"] if s["observation_month"] >= MONTHS[0]]
    detail = sorted(
        (s for k in ("extra", "early", "recent", "fill") for s in data[k]),
        key=lambda s: s["observation_month"],
    )
    if any(
        tuple(s["observation_month"] for s in rows) != MONTHS for rows in (main, detail)
    ):
        raise ValueError("nonconsecutive original panel")
    files = json.loads(cache_index.read_bytes())
    expected = {h for s in main + detail for h in pages(s)}
    if set(files) != expected or len(expected) != 172:
        raise ValueError("expected exactly the pinned bulletin set")
    rows = [
        collect(a, b, cache_index.resolve().parent, files)
        for a, b in zip(main, detail, strict=True)
    ]
    code = prior["code_sha256"].copy()
    for module in (
        "city_precision_source",
        "city_transfer_tables",
        "run_city_transfer_source",
    ):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    return {
        "kind": "public_resale_geographic_transfer_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "previous_sha256": PRIOR_SHA,
        "code_sha256": code,
        "historical_vintage_verified": False,
        "basis": "previous_month_equals_100",
        "groups": GROUPS,
        "sources": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache-index", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    result = build(args.cache_index)
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(path, len(result["sources"]), sha256(text.encode()).hexdigest())


if __name__ == "__main__":
    main()
