"""Re-read all three PBC saving, investment and consumption preferences by name."""

import argparse
import json
import re
import unicodedata
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, safe_output

from .city_resale_intent_source import BJ, DIGEST, INDEX, VISUAL
from .run_city_regime import _verified

LABELS = {"储蓄": "saving", "投资": "investment", "消费": "consumption"}
READINGS = {"2014Q3": (460, 360, 180), "2015Q1": (456, 359, 185)}
SHARE = re.compile(r"倾向于“更多(储蓄|消费|投资)”的居民占(\d{1,3}(?:\.\d)?)%")


def parse(text):
    s = "".join(unicodedata.normalize("NFKC", text).split())
    pairs = SHARE.findall(s)
    if len(pairs) != 3 or {k for k, _ in pairs} != LABELS.keys():
        raise ValueError("incomplete or duplicate preference responses")
    values = {LABELS[k]: int(Decimal(v) * 10) for k, v in pairs}
    if max(values.values()) > 1000 or abs(sum(values.values()) - 1000) > 1:
        raise ValueError("inconsistent response total")
    return values


def extract(root, r):
    import pymupdf
    from pypdf import PdfReader

    q = r["quarter"]
    raw = _verified(root / (q + ".pdf"), r["pdf_sha256"])
    if q in READINGS:
        if VISUAL[q][0] != r["pdf_sha256"]:
            raise ValueError("unverified visual record")
        values = dict(zip(LABELS.values(), READINGS[q], strict=True))
    else:
        with pymupdf.open(stream=raw, filetype="pdf") as doc:
            values = parse("".join(p.get_text() for p in doc))
        if values != parse(
            "".join(p.extract_text() for p in PdfReader(BytesIO(raw)).pages)
        ):
            raise ValueError(f"{q}: conflicting readings")
    return {
        "quarter": q,
        "pdf_sha256": r["pdf_sha256"],
        "tenths_pct": values,
        "method": "visual_page_2" if q in READINGS else "dual",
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
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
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
