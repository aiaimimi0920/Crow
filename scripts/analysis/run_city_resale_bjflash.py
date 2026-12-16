"""Review the fixed contemporaneous news sample or replay its signed directions."""

import argparse
import csv
import json
import re
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_fold_harness import RESALE
from .city_resale_bjflash import audit, evaluate, replay, signals
from .city_resale_repair import repair
from .run_city_regime import _verified
from .run_city_resale_rebase import REPAIR
from .run_city_resale_turn import PARENT, PARENT_SHA

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BJFLASH_PROTOCOL_20261214.md"
PROTOCOL_SHA = "7e64a34f3cf931fa3881bfe2cb2d758bd6dd0ca981dec332c8c91596a418db0a"
MANIFEST = "docs/analysis/six-month/CITY_RESALE_BJFLASH_SOURCES_20261214.csv"
MANIFEST_SHA = "7d0713e4d01ea5c9fee2451412cb3f03c687b7347c2bd91272b96c0afa4b2393"
ACQUIRED = "2026-12-14T19:36:45.5556246+08:00"


def verify_article(row, raw):
    encoding = "utf-8" if b"utf-8" in raw[:500].lower() else "gb18030"
    # Historical footers include unrelated undecodable bytes. Require clean article text.
    soup = BeautifulSoup(raw.decode(encoding, errors="replace"), "html.parser")
    (body,) = soup.select(".left_zw")
    (clock,) = soup.select(".left-time")
    text = re.sub(r"\s+", "", body.get_text())
    stamp = date.fromisoformat(row["published"]).strftime("%Y年%m月%d日")
    if (
        not clock.get_text(strip=True).removeprefix("参与互动()").startswith(stamp)
        or chr(65533) in text
        or "北京" not in text
        or row["volume_anchor"] not in text
        or row["price_anchor"] not in text
        or row["units"]
        and row["units"] + "套" not in text
    ):
        raise ValueError(f"unmatched source {row['cache_id']}")


def validate(r):
    pub = date.fromisoformat(r["published"])
    month = date.fromisoformat(r["month"] + "-01")
    if (
        pub.replace(day=1) != add_months(month, 1)
        or pub.day >= 12
        or not "2013-03" <= r["month"] <= "2020-09"
        or not re.fullmatch(r"\d+-\d+-\d+", r["cache_id"])
        or not re.fullmatch(
            r"https://www\.chinanews\.com\.cn/[a-z]+/"
            + pub.strftime("%Y/%m-%d/")
            + r["cache_id"].split("-")[-1]
            + r"\.shtml",
            r["url"],
        )
        or not re.fullmatch("[0-9a-f]{64}", r["sha256"])
        or not (r["volume"] or r["price"])
        or r["price"] not in ("", "-1", "0", "1")
        or r["volume"] not in ("", "-1", "1")
        or bool(r["volume"]) != bool(r["units"])
        or r["units"]
        and not re.fullmatch(r"[1-9]\d{3,4}", r["units"])
        or any(bool(r[k]) != bool(r[k + "_anchor"]) for k in ("price", "volume"))
    ):
        raise ValueError(f"invalid news input {r['cache_id']}")


def records(cache=None):
    raw = _verified(ROOT / MANIFEST, MANIFEST_SHA)
    rows = list(csv.DictReader(raw.decode().splitlines(), strict=True))
    if len(rows) != 67 or len({r["url"] for r in rows}) != len(rows):
        raise ValueError("unmatched article count")
    for r in rows:
        validate(r)
        if cache is not None:
            verify_article(
                r, _verified(cache / (r["cache_id"] + ".article"), r["sha256"])
            )
    return rows


def build():
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(OUTPUT_ROOT / PARENT, PARENT_SHA))
    files = {**doc["sources"], **doc["code_sha256"]}
    for f, h in files.items():
        _verified(ROOT / f, h)
    files.update({PROTOCOL: PROTOCOL_SHA, MANIFEST: MANIFEST_SHA})
    for module in (
        "city_fold_harness",
        "run_city_resale_turn",
        "run_city_resale_bjflash",
        "city_resale_bjflash",
    ):
        path = f"scripts/analysis/{module}.py"
        files[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    docs = {}
    for f, h in doc["inputs"].items():
        raw = _verified(OUTPUT_ROOT / f, h)
        if f in (RESALE.name, REPAIR):
            docs[f] = json.loads(raw)
    prices = repair(
        {
            date.fromisoformat(r["observation_month"] + "-01"): r
            for r in docs[RESALE.name]["sources"]
        },
        docs[REPAIR]["tables"]["III"]["changes"],
    )
    rows = records()
    panel = doc["publication_proxy"]["primary"]
    frozen = {
        w["origin"]: signals(rows, w["origin"])
        for w in panel["initial"]["windows"]
        if "2013-04" <= w["origin"] < "2020-11"
    }
    if len(frozen) != 91 or sum(len(ev["sources"]) for ev in frozen.values()) != len(
        rows
    ):
        raise ValueError("incomplete news assignment")
    result = {}
    for stage, group in panel.items():
        if doc["retrieval"]["primary"][stage]["windows"] or any(
            date.fromisoformat(w["issued_on"])
            >= datetime.fromisoformat(ACQUIRED).date()
            for w in group["windows"]
        ):
            raise ValueError("retrieval replay needed")
        result[stage] = evaluate(
            replay(group["windows"], frozen), doc["audit"][stage]["primary"]
        )
    return {
        "kind": "city_resale_bjflash_v1",
        "inputs": {**doc["inputs"], PARENT: PARENT_SHA},
        "files": files,
        "input_available_at": ACQUIRED,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": doc["retrieval"]["primary"],
        "publication_proxy": result,
        "audit": audit(panel, prices, frozen),
        "passed": all(all(g["checks"].values()) for g in result.values()),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--verify-cache", type=Path)
    group.add_argument("--output")
    args = parser.parse_args()
    if args.verify_cache:
        print("verified", len(records(args.verify_cache)))
    else:
        path = safe_output(args.output)
        raw = (
            json.dumps(build(), ensure_ascii=False, allow_nan=False, indent=2) + "\n"
        ).encode()
        with path.open("xb") as out:
            out.write(raw)
        print(path, sha256(raw).hexdigest())
