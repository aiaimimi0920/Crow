"""Original reported M1 and M2 growth, not subsequent historical restatements."""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT, safe_output

from .city_credit_source import month_of
from .market_release_2026 import BEIJING
from .run_city_credit import CREDIT, CREDIT_SHA
from .run_city_credit_source import MONTHS, read
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_LIQUIDITY_PROTOCOL_20261212.md"
PROTOCOL_SHA = "1697599601ff2b2c804ae9b027fe64fcef330906bb9cb577ef1fef6869f36f92"
PERIOD = tuple(m for m in MONTHS if m >= "2011-06")
RATE = re.compile(
    r"(广义货币\(M2\)|狭义货币\(M1\))余额[0-9]+(?:\.[0-9]+)?万亿元,"
    r"(与上年同期持平,)?同比(增长|下降)([0-9]{1,2}(?:\.[0-9])?)%"
)
NAMES = ("广义货币(M2)", "狭义货币(M1)")


def extract(raw: bytes, s: dict) -> dict:
    m = s["observation_month"]
    digest = sha256(raw).hexdigest()
    if digest != s["snapshot_sha256"]:
        raise ValueError(f"{m}: changed release")
    page = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
    headings = [h.get_text().strip() for h in page.select("h2") if h.get_text().strip()]
    if len(headings) != 1 or month_of(headings[0]) != m:
        raise ValueError(f"{m}: incorrect report month")
    stamp = datetime.fromisoformat(s["published_at"])
    content = page.get_text()
    if (
        stamp.tzinfo is None
        or content.count(stamp.astimezone(BEIJING).strftime("%Y-%m-%d %H:%M:%S")) != 1
    ):
        raise ValueError(f"{m}: mismatched publication")
    text = unicodedata.normalize("NFKC", re.sub(r"\s+", "", content))
    matches = list(RATE.finditer(text))
    if tuple(x[1] for x in matches) != NAMES or any(
        text.count(k + "余额") != 1 for k in NAMES
    ):
        raise ValueError(f"{m}: missing or ambiguous money supply growth")
    prefix = text[: matches[0].start()]
    if not (
        re.search(rf"(?<![0-9]){int(m[-2:])}月末,$", prefix)
        or (m.endswith("-12") and prefix.endswith("年末,"))
    ):
        raise ValueError(f"{m}: different month end")
    rates = {}
    for key, match in zip(("m2", "m1"), matches, strict=True):
        _, flat, action, value = match.groups()
        amount = int(Decimal(value) * 10) * (-1 if action == "下降" else 1)
        if flat and amount:
            raise ValueError(f"{m}: conflicting flat growth")
        rates[key] = {
            "text": action + value + "%",
            "tenths_pp": amount,
            "step_tenths_pp": 1 if "." in value else 10,
        }
    return rates


def collect(cache: Path | None) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(CREDIT, CREDIT_SHA))
    sources = [s for s in prior["sources"] if s["observation_month"] in PERIOD]
    if tuple(s["observation_month"] for s in sources) != PERIOD:
        raise ValueError("unexpected money supply calendar")

    def get(s: dict) -> dict:
        page = read(cache, s["observation_month"] + ".html", s["source_url"])
        rates = extract(page, s)
        at = datetime.now(BEIJING)
        if datetime.fromisoformat(s["input_available_at"]) > at:
            raise ValueError("extraction precedes pinned snapshot")
        return {
            **{
                k: s[k]
                for k in (
                    "observation_month",
                    "source_url",
                    "snapshot_sha256",
                    "published_at",
                )
            },
            "input_available_at": at.isoformat(),
            **rates,
        }

    with ThreadPoolExecutor(max_workers=3) as pool:
        result = list(pool.map(get, sources))
    return {
        "kind": "pbc_announced_m1_m2_growth_v1",
        "unit": "tenths_of_percentage_point_yoy",
        "historical_vintage_verified": False,
        "protocol_sha256": PROTOCOL_SHA,
        "prior_sha256": CREDIT_SHA,
        "extractor_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "sources": result,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--output", required=True)
    opt = parser.parse_args()
    path = safe_output(opt.output)
    result = collect(opt.cache)
    payload = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(payload)
    print(path, len(result["sources"]), sha256(payload.encode()).hexdigest())


if __name__ == "__main__":
    main()
