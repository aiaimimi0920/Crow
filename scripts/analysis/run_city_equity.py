"""Replay fixed, previously audited housing decisions against prior closing prices."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_decay_stability import DRAWS, SEED
from .city_equity import decision, score, summary
from .city_equity_source import INDEX_SHA, load
from .run_city_regime import _verified

BASE = OUTPUT_ROOT / "city-transfer-20261213-v1.json"
BASE_SHA = "0f151fbdc1d1d1b4ef470c5d224a332af84ec07b565e4862d3071781616f8f54"
DOCUMENTS = {
    "CITY_EQUITY_PROTOCOL_20261213.md": "428ba49a3843279cbea87e885d40d0a414a977765d49aa392510a1659f8303e6",
    "CITY_EQUITY_SOURCE_20261213.md": "7ba77fbcea5cd42e514660caa7f9bd85f4de6b274884d4414b839b76db8ca7ea",
}
BUNDLE = OUTPUT_ROOT / "cni-equity-20261213-v1"


def build() -> dict:
    for name, digest in DOCUMENTS.items():
        _verified(ROOT / "docs/analysis/six-month" / name, digest)
    base = json.loads(_verified(BASE, BASE_SHA))
    for name, digest in base["inputs"].items():
        _verified(OUTPUT_ROOT / name, digest)
    code = base["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_equity_source", "city_equity", "run_city_equity"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    quotes, metadata = load(BUNDLE)
    proxy: dict[str, dict] = {}
    for panel, n in (("primary", 175), ("external", 156)):
        proxy[panel] = {}
        for stage in ("initial", "revision"):
            if base["retrieval"][panel][stage] != {"windows": [], "accuracy": None}:
                raise ValueError("changed actual-day housing coverage")
            prior = base["publication_proxy"][panel][stage]
            rows = [score(w, stage, quotes) for w in prior["windows"]]
            recent = [w for w in rows if w["origin"][:7] >= "2020-07"]
            if len(rows) != n or len(recent) != 70:
                raise ValueError("unmatched housing origins")
            proxy[panel][stage] = {
                "windows": rows,
                "all": summary(rows),
                "recent": summary(recent),
            }
    checks = {k: decision(g) for k, g in proxy.items()}
    return {
        "kind": "public_resale_equity_veto_v1",
        "documents": DOCUMENTS,
        "inputs": {**base["inputs"], BASE.name: BASE_SHA},
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "source": {
            "index_sha256": INDEX_SHA,
            "evidence": metadata,
            "common_days": len(quotes.dates),
            "common_months": len(quotes.monthly),
        },
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": base["retrieval"],
        "publication_proxy": proxy,
        "decision": {
            "panels": checks,
            **{
                k: all(c[k] for c in checks.values())
                for k in ("filter_passed", "candidate_passed")
            },
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    result = build()
    text = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(path, sha256(text.encode()).hexdigest(), result["decision"])


if __name__ == "__main__":
    main()
