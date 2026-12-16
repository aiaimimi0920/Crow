"""Bind household and nonfinancial enterprise deposits to the RMB period in print."""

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

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEPOSITSHIFT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "c93e26d4ccfe8f46ad4b895fc144a6bf14e48d33a18538f4ffb297a9f79b9c6e"
LABELS = "|".join(credit.LABELS)
TOTAL = (
    rf"(?:^|。)(当月|[0-9]{{1,2}}月(?:当月|份)?|20[0-9]{{2}}年(?:全年)?|{LABELS}),?"
    rf"人民币存款{credit.AMOUNT}(?:,同比[多少][增减][0-9.]+万?亿元)?"
)
PAIR = re.compile(
    TOTAL
    + rf"[。,]其中,住户存款({credit.AMOUNT}),非金融企业存款({credit.AMOUNT}),财政性存款"
)
APRIL = re.compile(
    TOTAL + rf"。住户存款({credit.AMOUNT}),同比少减[0-9]+亿元。"
    rf"非金融企业存款({credit.AMOUNT}),同比少减[0-9]+亿元。前4个月"
)


def basis(label, month):
    n = int(month[-2:])
    if label in ("当月", f"{n}月份", f"{n}月", f"{n}月当月"):
        return "monthly"
    if credit.LABELS.get(label) == n or (
        n == 12 and label in (month[:4] + "年", month[:4] + "年全年")
    ):
        return "ytd"
    raise ValueError("unmatched deposit period")


def parse(text, month):
    if month == "2012-01":
        if (
            "受春节因素影响,企业存款向个人存款转移较多" not in text
            or "非金融企业存款" in text
        ):
            raise ValueError("unexpected January scope")
        return {}
    pattern = APRIL if month == "2022-04" else PAIR
    rows = {}
    for m in pattern.finditer(text):
        key = basis(m[1], month)
        if key in rows:
            raise ValueError("duplicate deposit basis")
        rows[key] = {
            name: credit._amount(*AMOUNT.search(m[i]).groups())
            for i, name in enumerate(("household", "firm"), 2)
        }
    for name in ("住户", "非金融企业"):
        if not rows or len(re.findall(name + "存款" + credit.AMOUNT, text)) != len(
            rows
        ):
            raise ValueError("unpaired deposit amounts")
    return rows


def collect(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    series = {}
    for row in reports():
        m = row["observation_month"]
        raw = read(cache, m + ".html", row["source_url"])
        try:
            if any(row[k] != v for k, v in credit.extract(raw, m).items()):
                raise ValueError("changed original report")
            body = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser").get_text()
            series[m] = parse(
                unicodedata.normalize("NFKC", re.sub(r"\s+", "", body)), m
            )
        except ValueError as exc:
            raise ValueError(f"{m}: {exc}") from exc
    return {
        "kind": "city_resale_depositshift_source_v1",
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
