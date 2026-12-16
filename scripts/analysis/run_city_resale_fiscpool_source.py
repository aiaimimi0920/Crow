"""Audit PBC fiscal and nonbank deposits within the RMB paragraph."""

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
from .run_city_resale_depositshift_source import PAIR, basis
from .run_city_resale_depositshift_source import parse as accounts
from .run_city_resale_termsplit_source import AMOUNT, reports

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FISCPOOL_PROTOCOL_20261215.md"
PROTOCOL_SHA = "6b12fcb110477663340360f98f82cd1afe5414f716a1715467f8102c8e967d7e"
F = "财政性存款"
B = "非银行业金融机构存款"
TAIL = re.compile(rf"({credit.AMOUNT})(?:,{B}({credit.AMOUNT}))?。")


def amount(text):
    match = AMOUNT.fullmatch(text.removeprefix("累计"))
    if not match:
        raise ValueError("unexpected deposit units")
    return credit._amount(*match.groups())


def parse(text, m):
    anchor = accounts(text, m)
    fiscal = {}
    nonbank = {}
    excluded = None
    if m == "2012-01":
        if (
            "当月人民币存款减少8000亿元,同比多减7800亿元。受春节因素影响" not in text
            or "住户存款增加1.68万亿元;财政性存款增加3518亿元。" not in text
        ):
            raise ValueError("unexpected January period")
        fiscal["monthly"] = amount("增加3518亿元")
    elif m == "2022-04":
        if (
            "4月份财政性存款增加410亿元,同比少增5367亿元" not in text
            or "。非银行业金融机构存款增加6716亿元。4月末" not in text
        ):
            raise ValueError("unexpected April deposit comment")
        fiscal["monthly"] = amount("增加410亿元")
        excluded = amount("增加6716亿元")
    else:
        for match in PAIR.finditer(text):
            key = basis(match[1], m)
            tail = TAIL.match(text, match.end())
            if not tail or key in fiscal or bool(tail[2]) != (m >= "2015-01"):
                raise ValueError("unmatched fiscal/nonbank pair")
            fiscal[key] = amount(tail[1])
            if tail[2]:
                nonbank[key] = amount(tail[2])
    if (m != "2012-01" and fiscal.keys() != anchor.keys()) or any(
        len(re.findall(name + credit.AMOUNT, text)) != n
        for name, n in ((F, len(fiscal)), (B, len(nonbank) + int(excluded is not None)))
    ):
        raise ValueError("unassigned deposit figures")
    return {"F": fiscal, "B": nonbank, "excluded_B": excluded}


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
                unicodedata.normalize("NFKC", re.sub(r"\s+", "", body)), m
            )
        except ValueError as exc:
            raise ValueError(f"{m}: {exc}") from exc
    return {
        "kind": "city_resale_fiscpool_source_v1",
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
