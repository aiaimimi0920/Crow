"""Verify the interbank and pledged repo weighted monthly rates twice per release."""

import argparse
import json
import re
import unicodedata
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT, safe_output

from .market_release_2026 import BEIJING
from .run_city_credit import CREDIT_SHA
from .run_city_credit_source import read
from .run_city_regime import _verified
from .run_city_resale_termsplit_source import reports

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MONEYCOST_PROTOCOL_20261214.md"
PROTOCOL_SHA = "9fa9454f63195f38011fa78727fd0bd321bdd62b8e24425af417d0950f3c6aeb"
NUMBER = r"([0-9]+(?:\.[0-9]{1,2})?)%"
JOINT = re.compile(
    r"同业拆借(?:月加权平均利率)?和质押式债券回购月加权平均利率均为" + NUMBER
)
INTER = re.compile(r"同业拆借月?加权平均利率为?" + NUMBER)
REPO = re.compile(r"质押式(?:债券)?回购月?加权平?均利率为?" + NUMBER)


def parse(text, month):
    pairs = []
    for match in JOINT.finditer(text):
        pairs.append((match.start(), match[1], match[1]))
    for a, b in zip(INTER.finditer(text), REPO.finditer(text), strict=True):
        if not a.end() <= b.start() <= a.end() + 120:
            raise ValueError("unmatched interbank rates")
        pairs.append((a.start(), a[1], b[1]))
    pairs.sort()
    if len(pairs) != 2 or pairs[0][1:] != pairs[1][1:]:
        raise ValueError("unconfirmed monthly interest rates")
    head, body = pairs
    before = text[head[0] : body[0]]
    period = rf"(?<![0-9])(?:当月|{int(month[-2:])}月份?),?(?:银行间(?:人民币)?市场)?$"
    if not re.search(period, before):
        raise ValueError("unmatched interest month")
    return head[1:]


def collect(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    series = {}
    for r in reports():
        m = r["observation_month"]
        raw = read(cache, m + ".html", r["source_url"])
        if sha256(raw).hexdigest() != r["snapshot_sha256"]:
            raise ValueError("unmatched financial report")
        body = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser").get_text()
        text = unicodedata.normalize("NFKC", re.sub(r"\s+", "", body))
        try:
            series[m] = parse(text, m)
        except ValueError as exc:
            raise ValueError(f"{m}: {exc}") from exc
    return {
        "kind": "city_resale_moneycost_source_v1",
        "historical_vintage_verified": False,
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "parent_sha256": CREDIT_SHA,
        "protocol_sha256": PROTOCOL_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "series": series,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    payload = (
        json.dumps(collect(args.cache), ensure_ascii=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as f:
        f.write(payload)
    print(path, sha256(payload).hexdigest())
