"""Replay the two Beijing calendar extensions against the unchanged four-city N."""

import argparse
import csv
import json
import re
from datetime import date
from hashlib import sha256
from pathlib import Path
from unicodedata import normalize

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_resale_bjedge import evaluate, freeze
from .run_city_regime import _verified
from .run_city_resale_bjflash import records
from .run_city_resale_signeddepth import history
from .run_city_resale_turn import PARENT

FLASH = "city-resale-bjflash-20261214-v1.json"
FLASH_SHA = "faf13100bc76df7962ca79e7c0151f2208642d6ae6fb47ecc0f55a0ef17eaec0"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BJEDGE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "7fd4d745a65ebd7b8e5045a547bde90051f9977c0405b0bc674d0881059381f3"
MANIFEST = "docs/analysis/six-month/CITY_RESALE_BJEDGE_SOURCES_20261214.csv"
MANIFEST_SHA = "7d6e9d4c4b384b5e69b86de7ab535172c9d4d648c7f24e6fc169c2cf5708b1df"
ACQUIRED = "2026-12-14T19:48:24.2153488+08:00"


def verify(r, raw):
    encoding = "utf-8" if b"utf-8" in raw[:500].lower() else "gb18030"
    soup = BeautifulSoup(raw.decode(encoding, errors="replace"), "html.parser")
    (body,) = soup.select(".left_zw")
    (clock,) = soup.select(".left_time,.left-time,.content_left_time")
    text = re.sub(r"\s+", "", body.get_text())
    stamp = date.fromisoformat(r["published"]).strftime("%Y年%m月%d日")
    if (
        not clock.get_text(strip=True).startswith(stamp)
        or chr(65533) in text
        or "北京" not in text
        or r["volume_anchor"] not in text
        or r["price_anchor"] not in text
        or r["units"]
        and r["units"] + "套" not in normalize("NFKC", text)
    ):
        raise ValueError(f"unmatched source {r['cache_id']}")


def edges(cache=None):
    raw = _verified(ROOT / MANIFEST, MANIFEST_SHA)
    rows = list(csv.DictReader(raw.decode().splitlines(), strict=True))
    if len(rows) != 31 or len({r["cache_id"] for r in rows}) != len(rows):
        raise ValueError("unexpected extension")
    for r in rows:
        day = date.fromisoformat(r["published"])
        if (
            day.day >= 12
            or not (
                "2011-10" <= r["published"] < "2013-04"
                or "2020-11" <= r["published"] < "2026-05"
            )
            or str(add_months(day.replace(day=1), -1))[:7] != r["month"]
            or not re.fullmatch(r"4-8-[0-9]+", r["cache_id"])
            or not re.fullmatch(
                r"https://www\.chinanews\.com\.cn/[a-z]+/"
                + day.strftime("%Y/%m-%d/")
                + r["cache_id"][4:]
                + r"\.shtml",
                r["url"],
            )
            or not re.fullmatch("[a-f0-9]{64}", r["sha256"])
            or r["price"] not in ("", "0", "1", "-1")
            or r["volume"] not in ("", "1", "-1")
            or not (r["price"] or r["volume"])
            or bool(r["volume"]) != bool(r["units"])
            or r["units"]
            and not re.fullmatch("[1-9][0-9]{3,4}", r["units"])
            or any(bool(r[k]) != bool(r[k + "_anchor"]) for k in ("price", "volume"))
        ):
            raise ValueError("invalid edge article")
        if cache is not None:
            verify(r, _verified(cache / (r["cache_id"] + ".article"), r["sha256"]))
    return rows


def build():
    old = json.loads(_verified(OUTPUT_ROOT / FLASH, FLASH_SHA))
    for f, h in old["inputs"].items():
        raw = _verified(OUTPUT_ROOT / f, h)
        if f == PARENT:
            doc = json.loads(raw)
    for f, h in old["files"].items():
        _verified(ROOT / f, h)
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    sources = {"sources": {}, "code_sha256": {}}
    registrations = history(sources)[0]["北京"]
    files = old["files"] | sources["sources"] | sources["code_sha256"]
    files.update({MANIFEST: MANIFEST_SHA, PROTOCOL: PROTOCOL_SHA})
    for module in (
        "run_city_resale_bjedge",
        "city_resale_bjedge",
        "run_city_resale_signeddepth",
    ):
        path = f"scripts/analysis/{module}.py"
        files[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    articles = records() + edges()
    groups = doc["publication_proxy"]["primary"]
    days = [w["origin"] for w in groups["initial"]["windows"]]
    panel = freeze(days, articles, registrations)
    if sum(len(r["sources"]) for r in panel.values()) != len(articles):
        raise ValueError("unassigned article")
    result = {}
    for stage, group in groups.items():
        windows = group["windows"]
        if (
            [w["origin"] for w in windows] != days
            or any(not w["origin"] <= w["issued_on"] < ACQUIRED[:10] for w in windows)
            or old["retrieval"][stage]["windows"]
        ):
            raise ValueError("incompatible forecast calendar")
        previous = old["publication_proxy"][stage]
        result[stage] = evaluate(windows, panel, articles, previous)
        if result[stage]["all"]["scores"]["N"] != previous["all"]["scores"]["N"]:
            raise ValueError("unmatched N")
    return {
        "kind": "city_resale_bjedge_v1",
        "inputs": {**old["inputs"], FLASH: FLASH_SHA},
        "files": files,
        "input_available_at": ACQUIRED,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": old["retrieval"],
        "signals": panel,
        "publication_proxy": result,
        "passed": all(
            all(checks.values())
            for r in result.values()
            for checks in r["checks"].values()
        ),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--verify-cache", type=Path)
    group.add_argument("--output")
    args = parser.parse_args()
    if args.verify_cache:
        print("verified", len(edges(args.verify_cache)))
    else:
        path = safe_output(args.output)
        raw = (
            json.dumps(build(), ensure_ascii=False, allow_nan=False, indent=2) + "\n"
        ).encode()
        with path.open("xb") as out:
            out.write(raw)
        print(path, sha256(raw).hexdigest())
