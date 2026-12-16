"""Extract new-home turnover alongside pinned resale rows from the same PDF."""

import argparse
import json
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_weekly_turnover import LINK, ZONE
from .run_city_regime import _verified
from .run_city_resale_turnspan import FACTS, FACTS_SHA
from .run_city_resale_turnspan_source import HEADER, TARGETS, VALUES, reports
from .run_city_volume_chain import TABLE_SHA

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BUYERSPLIT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "52962f37f7f79873b778831f690e71aef7a52e6dce7cd27662671f45a7896d99"
TITLE = "新房成交明细"


def table(pages, vendor, paired):
    text = "\n".join(pages)
    if text.count(TITLE) != 1 or vendor not in {"wind", "ifind"}:
        raise ValueError("unrecognized new-home table")
    body, sep, citation = text.split(TITLE)[1].partition("来源")
    if (
        not sep
        or not "".join(body.split()).startswith("（万平方米）" + HEADER)
        or vendor not in "".join(citation.split())[:20].lower()
    ):
        raise ValueError("unverified new-home header or vendor")
    seen = set()
    out = {}
    for line in body.splitlines():
        fields = line.split()
        if not fields or fields[0] not in TARGETS:
            continue
        k = fields[0]
        if k in seen:
            raise ValueError("duplicate city")
        seen.add(k)
        match = VALUES.fullmatch(" ".join(fields[1:]))
        if match and k in paired:
            area = int(match[1].replace(".", ""))
            rate = int(match[2])
            if area > 0 and rate > -100:
                out[k] = [area, rate]
    return out


def extract(cache, r, prior):
    import pymupdf

    code = LINK.fullmatch(r["url"])[1]
    if prior["code"] != code or prior["sha256"] != r["sha256"]:
        raise ValueError("unmatched report")
    path = (cache / f"H3_{code}_1.pdf").resolve()
    if path.parent != cache.resolve():
        raise ValueError("invalid input path")
    data = _verified(path, r["sha256"])
    index = int(r["table_page"]) - 1
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        if not 2 <= index < len(pdf):
            raise ValueError("invalid report page")
        pages = [pdf[i].get_text(sort=True) for i in range(index - 2, index + 1)]
    values = table(pages, r["vendor"], prior["cities"])
    first = next(i for i, t in enumerate(pages, index - 1) if TITLE in t)
    return {"code": code, "sha256": r["sha256"], "page": first, "cities": values}


def build(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    sources = [
        extract(cache, r, q) for r, q in zip(reports(), prior["sources"], strict=True)
    ]
    return {
        "kind": "city_resale_buyersplit_source_v1",
        "historical_vintage_verified": False,
        "input_available_at": datetime.now(ZONE).isoformat(),
        "protocol_sha256": PROTOCOL_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "resale_sha256": FACTS_SHA,
        "table_sha256": TABLE_SHA,
        "fields": ["weekly_area_1000_sqm", "weekly_yoy_pct"],
        "sources": sources,
    }


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    raw = (
        json.dumps(build(args.cache), ensure_ascii=False, allow_nan=False, indent=2)
        + "\n"
    ).encode()
    with path.open("xb") as f:
        f.write(raw)
    print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
