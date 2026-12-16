"""Only the RMB loan total immediately preceding the household breakdown."""

import argparse
import json
import re
import unicodedata
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT, safe_output

from . import city_credit_source as credit
from .market_release_2026 import BEIJING
from .run_city_credit import CREDIT_SHA
from .run_city_credit_source import read
from .run_city_regime import _verified
from .run_city_resale_termsplit_source import AMOUNT, reports

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOANSLICE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "28e67f905cb3df9db197e54925bfae5feeeff2897e9f02612e03fd98e391c114"
TOTAL = re.compile(r"人民币贷款(?:累计)?" + AMOUNT.pattern + r"(?:,[^。]*)?。$")


def parse(text, row):
    if (
        row["observation_month"] == "2022-04"
        and row["snapshot_sha256"] == credit.UNSPLIT_SHA
        and row.get("reason") == "purpose_breakdown_not_term"
        and not row["flows"]
        and not credit.HOUSEHOLD.search(text)
    ):
        return {}
    result = {}
    for h in credit.HOUSEHOLD.finditer(text):
        prefix = text[: h.start()]
        key = credit._basis(prefix, row["observation_month"], row["snapshot_sha256"])
        phrase = credit.PERIOD.search(prefix[-105:])
        totals = TOTAL.findall(phrase[0]) if phrase else []
        if (
            key in result
            or len(totals) != 1
            or credit._amount(*h.groups()) != row["flows"].get(key)
        ):
            raise ValueError("unmatched RMB total and household breakdown")
        result[key] = credit._amount(*totals[0])
    if not result or row["flows"].keys() != result.keys():
        raise ValueError("incomplete credit panel")
    return result


def collect(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    series = {}
    for row in reports():
        m = row["observation_month"]
        raw = read(cache, m + ".html", row["source_url"])
        if any(row[k] != v for k, v in credit.extract(raw, m).items()):
            raise ValueError(f"{m}: changed PBC report")
        body = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser").get_text()
        try:
            series[m] = parse(
                unicodedata.normalize("NFKC", re.sub(r"\s+", "", body)), row
            )
        except ValueError as exc:
            raise ValueError(f"{m}: {exc}") from exc
    return {
        "kind": "city_resale_loanslice_source_v1",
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
