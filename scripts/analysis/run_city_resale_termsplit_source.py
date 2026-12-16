"""Pair household short and medium/long flows from the very same PBC paragraph."""

import argparse
import json
import re
import unicodedata
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT, safe_output

from . import city_credit_source as src
from .market_release_2026 import BEIJING
from .run_city_credit import CREDIT, CREDIT_SHA, MONTHS
from .run_city_credit_source import read
from .run_city_regime import _verified

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TERMSPLIT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "24ea2742c4ae47066b57ff241a0dda1a7d0b847bfc1f58881042c28231e8ad83"
AMOUNT = re.compile(r"(增加|减少)([0-9]+(?:\.[0-9]+)?)(万?亿元)")


def reports():
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(CREDIT, CREDIT_SHA))
    _verified(Path(src.__file__), doc["extractor_sha256"])
    rows = doc["sources"]
    if tuple(r["observation_month"] for r in rows) != MONTHS:
        raise ValueError("unmatched PBC panel")
    return [r for r in rows if r["observation_month"] >= "2012-01"]


def amounts(paragraph, expected):
    values = [src._amount(*x) for x in AMOUNT.findall(paragraph)]
    if len(values) != 3 or values[-1] != expected:
        raise ValueError("different household term amounts")
    total, short, long = values
    gap = total["flow_yi"] - short["flow_yi"] - long["flow_yi"]
    if 2 * abs(gap) > sum(v["tick_yi"] for v in values):
        raise ValueError("unreconciled household credit")
    return short


def extract(raw, row):
    month = row["observation_month"]
    base = src.extract(raw, month)
    if any(row[k] != v for k, v in base.items()):
        raise ValueError("changed PBC release")
    body = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser").get_text()
    text = unicodedata.normalize("NFKC", re.sub(r"\s+", "", body))
    result = {}
    for m in src.HOUSEHOLD.finditer(text):
        key = src._basis(text[: m.start()], month, row["snapshot_sha256"])
        if key in result:
            raise ValueError("repeated household period")
        result[key] = amounts(m[0], row["flows"][key])
    if result.keys() != row["flows"].keys():
        raise ValueError("different PBC periods")
    return result


def build(cache):
    data = {}
    for row in reports():
        month = row["observation_month"]
        raw = read(cache, month + ".html", row["source_url"])
        try:
            data[month] = extract(raw, row)
        except ValueError as exc:
            raise ValueError(f"{month}: {exc}") from exc
    return {
        "kind": "city_resale_termsplit_source_v1",
        "historical_vintage_verified": False,
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "parent_sha256": CREDIT_SHA,
        "protocol_sha256": PROTOCOL_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "short_flows": data,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    payload = (
        json.dumps(build(args.cache), ensure_ascii=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as f:
        f.write(payload)
    print(path, sha256(payload).hexdigest())
