"""Reconcile term growth against same-paragraph household totals."""

import argparse
import json
import re
import unicodedata
from datetime import datetime
from functools import partial
from hashlib import sha256
from pathlib import Path

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import safe_output

from . import city_credit_source as credit
from . import run_city_resale_termsplit as prior
from .city_resale_termlift import Study, interval, restrict
from .market_release_2026 import BEIJING
from .run_city_credit_source import read
from .run_city_resale_stockload import evaluate
from .run_city_resale_termsplit_source import AMOUNT, reports

PARENT = "city-resale-termsplit-20261214-v1.json"
PARENT_SHA = "ff64e7076b6013f65fc590c7efa7a11d560061332ce1bf20ad198f702690af25"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TERMLIFT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "2b0e7ceceeab335a7c92d621113ef2a120c0d4a472ac7a930745f00aa9a38ec6"


def totals(cache, short):
    index = {}
    for r in reports():
        month = r["observation_month"]
        raw = read(cache, month + ".html", r["source_url"])
        if sha256(raw).hexdigest() != r["snapshot_sha256"]:
            raise ValueError("unmatched PBC page")
        body = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser").get_text()
        text = unicodedata.normalize("NFKC", re.sub(r"\s+", "", body))
        amounts = {}
        for m in credit.HOUSEHOLD.finditer(text):
            key = credit._basis(text[: m.start()], month, r["snapshot_sha256"])
            total, s, l = [credit._amount(*x) for x in AMOUNT.findall(m[0])]
            if key in amounts or s != short[month][key] or l != r["flows"][key]:
                raise ValueError("unmatched term amounts")
            amounts[key] = interval(total), interval(s), interval(l)
        if amounts.keys() != r["flows"].keys():
            raise ValueError("unmatched term report")
        if amounts:
            basis = "ytd" if "ytd" in amounts else "monthly"
            t, s, l = amounts[basis]
            index[month] = {
                "day": r["published_at"][:10],
                "basis": basis,
                "total": t,
                "long": restrict(t, l, s),
                "short": restrict(t, s, l),
            }
    return index


def build(cache):
    pair, actual, facts = prior.calendars()
    index = totals(cache, facts["short_flows"])
    stamp = datetime.now(BEIJING)
    if stamp < datetime.fromisoformat(facts["input_available_at"]):
        raise ValueError("term extraction clock regressed")
    combined = [
        {m: (max(day, stamp.date()), flows) for m, (day, flows) in cal.items()}
        for cal in actual
    ]
    out = evaluate(
        PARENT,
        PARENT_SHA,
        PROTOCOL,
        PROTOCOL_SHA,
        partial(Study, calendars=pair, retrieval=combined, totals=index),
        "city_resale_termlift",
        {"D": "D", "A": "A"},
    )
    out["sources"][PROTOCOL] = PROTOCOL_SHA
    out["total_extracted"] = stamp.isoformat()
    out["total_intervals"] = index
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    payload = (
        json.dumps(build(args.cache), ensure_ascii=False, allow_nan=False, indent=2)
        + "\n"
    ).encode()
    with path.open("xb") as f:
        f.write(payload)
    print(path, sha256(payload).hexdigest())
