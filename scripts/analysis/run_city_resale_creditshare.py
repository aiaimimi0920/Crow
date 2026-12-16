"""Pair Beijing narrative and provincial stock growth against frozen city forecasts."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_creditshare import DIGEST, MANIFEST, PAIRS, read, regions, replay
from .city_resale_provinceflow import read as provinces
from .run_city_regime import _verified
from .run_city_resale_askpress import evaluate
from .run_city_resale_peakcover import panels
from .run_city_resale_signseason import EVENTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-provinceweak-20261215-v1.json"
PARENT_SHA = "1a029088a1678f3f7e4c08b1e96cbb21bc964a3445d8d29ccf70ecc534477679"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CREDITSHARE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "7392d70cc8a3c18b6da2259940142fd56f1ada8f513beec1ed446dd456cf402d"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clock")
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, MANIFEST: DIGEST})
    bj, banks = read(), provinces()
    times = [r["taken"] for r in bj.values()]
    past = json.loads(_verified(OUTPUT_ROOT / EVENTS, doc["inputs"][EVENTS]))[
        "publication_proxy"
    ]
    results = {}
    for s, key, rows, cal, _ in panels(doc, proxy, markets, books):
        if rows[-1]["issued_on"] >= min(times)[:10]:
            raise ValueError("review acquisition")
        prior = doc["publication_proxy"][s]["results"][key]
        seq, tape = replay(rows, cal, past[s]["results"][key]["ledger"], bj, banks)
        z = evaluate(seq, tape, PAIRS, "P", "B", "BNKJ", "CLQ")
        if any(
            z[tag]["scores"][a] != prior[tag]["scores"][a]
            for a in "BNKJ"
            for tag in ("all", "recent")
        ):
            raise ValueError("different comparisons")
        z["regions"] = regions(seq)
        g = results.setdefault(s, {"results": {}, "checks": {}})
        g["results"][key] = z
        if key in ("primary", "joint"):
            g["checks"][key] = z["passes"]
        if key == "joint":
            for reg, sub in z["regions"].items():
                for a, v in sub.items():
                    g["checks"][reg + "_" + a] = v["net"] > 0 and v["mae_delta_pp"] <= 0
        if key == "market16":
            v = z["all"]["pairs"]["P-B"]
            g["checks"][key] = v["net"] > 0 and v["mae_delta_pp"] <= 0
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_creditshare"
    )
    src = "scripts/analysis/city_resale_creditshare_source.py"
    out["code_sha256"][src] = sha256((ROOT / src).read_bytes()).hexdigest()
    out.update(
        news_available_at=max(times + [doc["news_available_at"]]),
        independent_city_verified=False,
    )
    return out


if __name__ == "__main__":
    run(build)
