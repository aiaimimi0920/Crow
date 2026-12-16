"""Reconstruct the city panel and score provincial signals on unchanged clocks."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_provinceflow import DIGEST, MANIFEST, PAIRS, audit, read, replay
from .run_city_regime import _verified
from .run_city_resale_askpress import evaluate
from .run_city_resale_peakcover import panels
from .run_city_resale_signseason import EVENTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-szrefill-20261215-v1.json"
PARENT_SHA = "e610c795ce5534341d19e8a319827eaa57b3420e73765ed88421a417dcffddd9"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PROVINCEFLOW_PROTOCOL_20261215.md"
PROTOCOL_SHA = "2d714eb6102251f4f15286d314f771ed47897ec3da5768396a0346e96ba91152"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clock")
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, MANIFEST: DIGEST})
    banks = read()
    times = [r["taken"] for b in banks.values() for r in b.values()]
    base = json.loads(_verified(OUTPUT_ROOT / EVENTS, doc["inputs"][EVENTS]))[
        "publication_proxy"
    ]
    results = {}
    for s, key, rows, cal, _ in panels(doc, proxy, markets, books):
        if rows[-1]["issued_on"] >= min(times)[:10]:
            raise ValueError("review release clock")
        prior = doc["publication_proxy"][s]["results"][key]
        seq, ledger, log = replay(rows, cal, banks, base[s]["results"][key]["ledger"])
        stats = evaluate(seq, ledger, PAIRS, "P", "B", "BNKJ", "ACQL")
        for tag in ("all", "recent"):
            ref = prior[tag]["scores"]
            if ref["B"] != ref["b"] or any(
                stats[tag]["scores"][a] != ref[a] for a in "BNKJ"
            ):
                raise ValueError("unmatched controls")
        stats.update(provinces=audit(seq, ledger), calendar=log)
        g = results.setdefault(s, {"results": {}, "checks": {}})
        g["results"][key] = stats
        if key in ("primary", "joint"):
            g["checks"][key] = stats["passes"]
        if key in ("joint", "market16"):
            for p, z in stats["provinces"].items():
                if z["n"]:
                    g["checks"][key + "_" + p] = z["net"] > 0 and z["mae_delta_pp"] <= 0
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panel")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_provinceflow"
    )
    source = "scripts/analysis/city_resale_provinceflow_source.py"
    out["code_sha256"][source] = sha256((ROOT / source).read_bytes()).hexdigest()
    out.update(news_available_at=max(times), independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
