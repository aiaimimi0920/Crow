"""Read the spending question separately from the PBC house-price expectations."""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from importlib import import_module
from importlib.metadata import version
from io import BytesIO
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT, safe_output

from .city_expectations_source import QUARTERS, TITLE, quarter
from .market_release_2026 import BEIJING
from .run_city_credit_source import read
from .run_city_expectations import SURVEY, SURVEY_SHA
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_HOUSEHOLD_LEAD_PROTOCOL_20261213.md"
PROTOCOL_SHA = "86f8870d58d7f5f2b9db98892e2b73e7cf37c4dcbbc1c297727bc8bf80c3b728"
PERIODS = tuple(q for q in QUARTERS if q >= "2016Q4")
NUMBER = r"([0-9]{1,3}(?:\.[0-9])?)%"


def percent(text: str, pattern: str) -> int:
    values = re.findall(pattern, text)
    if len(values) != 1 or Decimal(values[0]) > 100:
        raise ValueError("invalid or ambiguous survey percentage")
    return int(Decimal(values[0]) * 10)


def extract(text: str, q: str) -> dict:
    normalized = "".join(unicodedata.normalize("NFKC", text).split())
    title = TITLE.search(normalized[:170])
    if not title or quarter(title[0]) != q or q not in PERIODS:
        raise ValueError("incorrect survey period")
    blocks = re.findall(r"未来[三3]个月准备增加支出的项目([^。]+)。", normalized)
    if len(blocks) != 1:
        raise ValueError("no unique spending question")
    block = blocks[0]
    if q >= "2025Q1":
        if (
            "前五位" not in block
            or "购房" in block
            or len(re.findall(NUMBER, block)) != 5
        ):
            raise ValueError("changed top-five disclosure")
        purchase = None
    else:
        if "由高到低排序" not in block:
            raise ValueError("unexpected spending disclosure")
        purchase = percent(block, r"购房\(" + NUMBER + r"\)")
    return {
        "purchase": purchase,
        "income": percent(normalized, "收入信心指数为" + NUMBER),
        "jobs": percent(normalized, "就业预期指数为" + NUMBER),
    }


def collect(cache: Path) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(SURVEY, SURVEY_SHA))
    sources = []
    reader = import_module("pypdf").PdfReader
    for row in prior["sources"]:
        q = row["quarter"]
        if q not in PERIODS:
            continue
        raw = read(cache, q + ".pdf", row["pdf_url"])
        if sha256(raw).hexdigest() != row["pdf_sha256"]:
            raise ValueError("changed survey PDF")
        text = "".join(p.extract_text() for p in reader(BytesIO(raw)).pages)
        values = extract(text, q)
        now = datetime.now(BEIJING)
        if (
            not datetime.fromisoformat(row["published_at"])
            <= datetime.fromisoformat(row["input_available_at"])
            <= now
        ):
            raise ValueError("invalid survey retrieval")
        sources.append(
            {
                **{
                    k: row[k]
                    for k in (
                        "quarter",
                        "published_at",
                        "input_available_at",
                        "pdf_sha256",
                        "pdf_url",
                        "url",
                    )
                },
                "extracted_at": now.isoformat(),
                "tenths_pct": values,
            }
        )
    if tuple(r["quarter"] for r in sources) != PERIODS:
        raise ValueError("incomplete spending survey calendar")
    return {
        "kind": "pbc_household_spending_v1",
        "sources": sources,
        "parent_sha256": SURVEY_SHA,
        "protocol_sha256": PROTOCOL_SHA,
        "extractor_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "pypdf": version("pypdf"),
        "historical_vintage_verified": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    raw = (
        json.dumps(collect(args.cache), ensure_ascii=False, allow_nan=False, indent=2)
        + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
