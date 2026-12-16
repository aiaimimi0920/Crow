"""Reconcile business loan and bill flows to the period of each RMB paragraph."""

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

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BILLTURN_PROTOCOL_20261214.md"
PROTOCOL_SHA = "28bfcd54379125fe8e53b94ce0d87cc21ebbcff5c2f3c9fc7aaccadbd555d27b"
DEPARTMENTS = ("非金融企业及其他部门", "非金融企业及机关团体", "企(事)业单位")
FLOW = credit.AMOUNT
BUSINESS = re.compile(
    "(" + "|".join(map(re.escape, DEPARTMENTS)) + ")"
    rf"贷款{FLOW},(?:同比[多少]增[0-9]+万?亿元,)?其中,短期贷款{FLOW},"
    rf"中长期贷款({FLOW}),票据融资({FLOW})[;。]"
)


def parse(text, row):
    month = row["observation_month"]
    digest = row["snapshot_sha256"]
    periods = {}
    if month == "2022-04" and digest == credit.UNSPLIT_SHA:
        # Household purpose categories replaced terms, but not the business split.
        anchor = re.search(
            r"4月份人民币贷款增加6454亿元,[^。]+。住户贷款[^。]+。其中,住房贷款[^。]+。",
            text,
        )
        if not anchor:
            raise ValueError("unmatched April RMB paragraph")
        periods["monthly"] = anchor.end()
    else:
        for m in credit.HOUSEHOLD.finditer(text):
            key = credit._basis(text[: m.start()], month, digest)
            if key in periods or credit._amount(*m.groups()) != row["flows"].get(key):
                raise ValueError("inconsistent household anchor")
            periods[key] = m.end()
        if periods.keys() != row["flows"].keys():
            raise ValueError("unmatched household periods")
    if not periods or text.count("票据融资") != len(periods):
        raise ValueError("unexpected number of business sections")
    flows = {}
    for key, start in periods.items():
        match = BUSINESS.match(text, start)
        if not match:
            raise ValueError("unpaired business paragraph")
        flows[key] = {
            "department": match[1],
            **{
                field: credit._amount(*AMOUNT.search(match[i]).groups())
                for i, field in enumerate(("long", "bill"), 2)
            },
        }
    return flows


def collect(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    series = {}
    for r in reports():
        m = r["observation_month"]
        raw = read(cache, m + ".html", r["source_url"])
        if sha256(raw).hexdigest() != r["snapshot_sha256"]:
            raise ValueError("unmatched PBC document")
        body = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser").get_text()
        text = unicodedata.normalize("NFKC", re.sub(r"\s+", "", body))
        try:
            series[m] = parse(text, r)
        except ValueError as exc:
            raise ValueError(f"{m}: {exc}") from exc
    return {
        "kind": "city_resale_billturn_source_v1",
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
