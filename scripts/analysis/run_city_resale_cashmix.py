"""Compare enterprise and household liquidity on the fixed issue calendar."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_cashmix import evaluate, replay
from .run_city_regime import _verified
from .run_city_resale_cashmix_source import PROTOCOL, PROTOCOL_SHA
from .run_city_resale_peakcover import panels
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-halfbound-20261215-v1.json"
PARENT_SHA = "caf5ba7d0f0253ac99da3576bc80ea040d75f40ee404475c9ce04bee2cf59b9d"
SOURCE = "city-resale-cashmix-source-20261215-v2.json"
SOURCE_SHA = "0a1a416feaeb257b2964fd2062c9998aa16e39a4f6bcec3582855b307f62007f"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    src = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    if (
        src["protocol_sha256"] != PROTOCOL_SHA
        or not src["inputs"].items() <= doc["inputs"].items()
    ):
        raise ValueError("different deposit inputs")
    path = "scripts/analysis/run_city_resale_cashmix_source.py"
    _verified(ROOT / path, src["script_sha256"])
    doc["code_sha256"][path] = src["script_sha256"]
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    doc["inputs"][SOURCE] = SOURCE_SHA
    results = {}
    for s, k, rows, _, _ in panels(doc, proxy, markets, books):
        group = results.setdefault(s, {"checks": {}, "results": {}})
        if rows[-1]["issued_on"] >= src["input_available_at"][:10]:
            raise ValueError("review retrieval overlap")
        seq = replay(rows, src["cities"])
        z = evaluate(seq, doc["publication_proxy"][s]["results"][k], k)
        group["results"][k] = z
        if k != "market16":
            group["checks"][k] = all(z["gates"].values())
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_cashmix")
    out["deposit_available_at"] = src["input_available_at"]
    return out


if __name__ == "__main__":
    run(build)
