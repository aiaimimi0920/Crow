"""Compare the base-adjusted screen to the exact monthly and persistent controls."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_dualleader import prices, transfer
from .city_resale_leaderbase import PAIRS, replay
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_askpress import evaluate
from .run_city_resale_peakcover import panels
from .run_city_resale_signseason import EVENTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-dualleader-20261215-v1.json"
PARENT_SHA = "fdf62f7ed3de38b0e52004c5e93ac212b31b8a392aa780bdc1865374f23803db"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LEADERBASE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "7ae8226e8a440b460fb08e8827c627e609faf7ab86b4cac6f37ed79571955782"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    past = json.loads(_verified(OUTPUT_ROOT / EVENTS, doc["inputs"][EVENTS]))[
        "publication_proxy"
    ]
    pairs = calendars(doc, books)
    series = [prices(pair) for pair in pairs]
    results = {}
    for s, key, rows, _, _ in panels(doc, proxy, markets, books):
        prior = doc["publication_proxy"][s]["results"][key]
        small = key == "market16"
        seq, tape = replay(
            rows,
            pairs[small],
            series[small],
            past[s]["results"][key]["ledger"],
            prior["ledger"],
        )
        z = evaluate(seq, tape, PAIRS, "P", "B", "BNJKAR", "LQV")
        for tag in ("all", "recent"):
            old = prior[tag]["scores"]
            if any(
                z[tag]["scores"][a] != old["P" if a == "R" else a] for a in "BNJKAR"
            ):
                raise ValueError("different paired predictions")
        g = results.setdefault(s, {"results": {}, "checks": {}})
        g["results"][key] = z
        if key in ("primary", "joint"):
            g["checks"][key] = z["passes"]
        if key == "joint":
            z["transfer"] = transfer(seq)
            for name, v in z["transfer"].items():
                g["checks"][name] = v["net"] > 0 and v["mae_delta_pp"] <= 0
        if key in ("external", "market16"):
            v = z["all"]["pairs"]["P-B"]
            g["checks"][key] = v["net"] > 0 and v["mae_delta_pp"] <= 0
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_leaderbase"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
