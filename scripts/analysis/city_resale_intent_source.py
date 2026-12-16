"""Verify the national PBC housing intentions against two readers of each archived PDF."""

import argparse
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .run_city_regime import _verified

INDEX = "city-expectations-source-20261213-v1.json"
DIGEST = "52970fb3a999c57c111cf86fb78360597bb6221f96f185f46ef9de58478deed4"
VISUAL = {
    "2014Q3": ("1d15624894d715bf3afa93e95f538c767e5830338a22dade9f4a6347be7ad899", 142),
    "2015Q1": ("f5fb2eeb394bf742a545417e54d2e5379c76112b60b9829f444791d6ad4008f4", 138),
}
BJ = timezone(timedelta(hours=8))
NUMBER = r"(\d{1,3}(?:\.\d)?)%"
PLAN = re.compile(r"未来3个月内准备出手购(?:房|买住房)的居民占比为" + NUMBER)
ITEM = re.compile(r"未来[三3]个月准备增加支出的项目[^。]{1,250}。")
COST = re.compile(r"购房\(" + NUMBER + r"\)")


def day(raw):
    if not raw:
        return None
    s = raw.replace("'", "")
    if len(s) == 16:
        return (
            datetime.strptime(s, "D:%Y%m%d%H%M%S").replace(tzinfo=BJ).date()
            + timedelta(days=1)
        ).isoformat()
    d = datetime.strptime(s, "D:%Y%m%d%H%M%S%z")
    return str(max(d.date(), d.astimezone(BJ).date()))


def share(text, quarter):
    s = "".join(unicodedata.normalize("NFKC", text).split())
    direct = PLAN.findall(s)
    lists = ITEM.findall(s)
    if len(direct) != int(quarter <= "2017Q1") or len(lists) != int(
        quarter >= "2016Q4"
    ):
        raise ValueError(f"{quarter}: unexpected survey wording")
    if quarter >= "2025Q1":
        if "前五位" not in lists[0] or "购房" in lists[0]:
            raise ValueError("unexpected top five")
        return None
    found = COST.findall(lists[0]) if lists else direct
    if len(found) != 1 or (direct and Decimal(found[0]) != Decimal(direct[0])):
        raise ValueError(f"{quarter}: missing or conflicting answers")
    v = int(Decimal(found[0]) * 10)
    if not 0 <= v <= 1000:
        raise ValueError("invalid share")
    return v


def extract(root, r):
    import pymupdf
    from pypdf import PdfReader

    q = r["quarter"]
    raw = _verified(root / (q + ".pdf"), r["pdf_sha256"])
    with pymupdf.open(stream=raw, filetype="pdf") as doc:
        dates = [doc.metadata[k] for k in ("creationDate", "modDate")]
        if q in VISUAL:
            h, v = VISUAL[q]
            if h != r["pdf_sha256"]:
                raise ValueError("unverified visual record")
        else:
            v = share("".join(p.get_text() for p in doc), q)
            other = share(
                "".join(p.extract_text() for p in PdfReader(BytesIO(raw)).pages), q
            )
            if other != v:
                raise ValueError(f"{q}: conflicting readers")
    visible = max([r["published_at"][:10]] + [day(z) for z in dates if z])
    return {
        "quarter": q,
        "created": dates[0],
        "modified": dates[1],
        "visible": visible,
        "type": "direct"
        if q < "2016Q4"
        else "spending"
        if v is not None
        else "unlisted",
        "intent": v,
        "method": "visual_page_2" if q in VISUAL else "dual",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    rows = json.loads(_verified(OUTPUT_ROOT / INDEX, DIGEST))["sources"]
    result = {
        "index_sha256": DIGEST,
        "script_sha256": sha256(
            (ROOT / "scripts/analysis/city_resale_intent_source.py").read_bytes()
        ).hexdigest(),
        "sources": [extract(args.cache, r) for r in rows],
        "extracted_at": datetime.now(BJ).isoformat(),
    }
    raw = (
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
