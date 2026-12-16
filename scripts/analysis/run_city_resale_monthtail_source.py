"""Extract only the month-to-date columns of previously admitted resale rows."""

import json
import os
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_weekly_turnover import ZONE
from .run_city_regime import _verified
from .run_city_resale_stockdrain import WOW, WOW_SHA
from .run_city_resale_stockdrain_source import FACTS, FACTS_SHA, TURN, TURN_SHA, aligned
from .run_city_resale_turnspan_source import HEADER, table

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MONTHTAIL_PROTOCOL_20261216.md"
PROTOCOL_SHA = "1af6bb73fbbab44e6babddd260d7444b03d0bddf7e81d2355ce5bc792733bd9d"
INPUTS = {FACTS: FACTS_SHA, TURN: TURN_SHA, WOW: WOW_SHA}


def extract(text, vendor, expected, wow):
    if table(text) != expected or expected.keys() != wow.keys():
        raise ValueError("unmatched accepted rows")
    body, sep, citation = text.split("二手房成交明细", 1)[1].partition("来源")
    if (
        not sep
        or not "".join(body.split()).startswith("（万平方米）" + HEADER)
        or vendor not in "".join(citation.split())[:20].lower()
    ):
        raise ValueError("unconfirmed units or vendor")
    result = {}
    for line in body.splitlines():
        fields = line.split()
        if not fields or fields[0] not in expected:
            continue
        city, _, pct, _, area, yoy, _, _ = fields
        if int(pct[:-1]) != wow[city] or int(yoy[:-1]) < -100:
            raise ValueError("invalid turnover row")
        result[city] = [int(area.replace(".", "")), int(yoy[:-1])]
    if result.keys() != expected.keys():
        raise ValueError("missing month values")
    return result


def build():
    import pymupdf

    cache = Path(os.environ["CROW_GJ_CACHE"]).resolve(strict=True)
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    data = {
        name: json.loads(_verified(OUTPUT_ROOT / name, h)) for name, h in INPUTS.items()
    }
    weekly = data[WOW]["weekly_wow_pct"]
    reports = {}
    for r, f in aligned(data[FACTS]["editions"], data[TURN]["sources"]):
        code = r["code"]
        path = (cache / f"H3_{code}_1.pdf").resolve(strict=True)
        if path.parent != cache or code in reports:
            raise ValueError("invalid report location")
        raw = _verified(path, r["sha256"])
        page = r["anchor"] - 1
        with pymupdf.open(stream=raw, filetype="pdf") as pdf:
            text = "\n".join(pdf[j].get_text(sort=True) for j in (page, page + 1))
        reports[code] = extract(text, r["vendor"], f["cities"], weekly[code])
    if len(reports) != 150 or reports.keys() != weekly.keys():
        raise ValueError("incomplete report set")
    return {
        "kind": "city_resale_monthtail_source_v1",
        "inputs": INPUTS,
        "protocol_sha256": PROTOCOL_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "historical_vintage_verified": False,
        "input_available_at": datetime.now(ZONE).isoformat(),
        "fields": ["month_to_date_1000_sqm", "month_to_date_yoy_pct"],
        "reports": reports,
    }


if __name__ == "__main__":
    run(build)
