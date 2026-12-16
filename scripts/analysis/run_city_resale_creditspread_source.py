"""Read the headline RMB balances, not the narrower social financing series."""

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

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CREDITSPREAD_PROTOCOL_20261214.md"
PROTOCOL_SHA = "623a28951604aa598c587e336c1d7432a46b9e9fc8f2f486a145a4fd6c103897"
BALANCE = r"[1-9][0-9]{1,2}(?:\.[0-9]{1,2})?"
RATE = r"[0-9]{1,2}(?:\.[0-9])?"
PAIR = re.compile(
    rf"本外币([贷存]款)余额({BALANCE})万亿元,同比增长{RATE}%。(?:([0-9]+)?月末)?"
    rf"人民币\1余额({BALANCE})万亿元,同比增长({RATE})%"
)


def parse(text, month):
    matches = list(PAIR.finditer(text))
    by_kind = {m[1]: m for m in matches}
    if len(matches) != 2 or set(by_kind) != {"贷款", "存款"}:
        raise ValueError("unmatched RMB balance pair")
    result = []
    for kind in ("贷款", "存款"):
        m = by_kind[kind]
        if m[3] and int(m[3]) != int(month[-2:]):
            raise ValueError("wrong balance month")
        if float(m[4]) > float(m[2]):
            raise ValueError("RMB exceeds combined balance")
        result.append((m[4], m[5]))
    return result


def collect(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    series = {}
    for r in reports():
        m = r["observation_month"]
        raw = read(cache, m + ".html", r["source_url"])
        if sha256(raw).hexdigest() != r["snapshot_sha256"]:
            raise ValueError("unmatched monetary statistics")
        body = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser").get_text()
        text = unicodedata.normalize("NFKC", re.sub(r"\s+", "", body))
        try:
            series[m] = parse(text, m)
        except ValueError as exc:
            raise ValueError(f"{m}: {exc}") from exc
    return {
        "kind": "city_resale_creditspread_source_v1",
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
