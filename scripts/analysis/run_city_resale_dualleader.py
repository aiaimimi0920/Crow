"""Replay a common leadership screen with two disjoint comparison universes."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_dualleader import PAIRS, prices, replay, transfer
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_askpress import evaluate
from .run_city_resale_peakcover import panels
from .run_city_resale_signseason import EVENTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-creditshare-20261215-v1.json"
PARENT_SHA = "1a4719bbe1c518e3f824d8afafd712c1d59a6e141afb1d01edc5b57b2bc4176f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DUALLEADER_PROTOCOL_20261215.md"
PROTOCOL_SHA = "d78282e1b38782887468ffc99fb4bee1832f33be77427b6f5b6950541bfa84f8"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    past = json.loads(_verified(OUTPUT_ROOT / EVENTS, doc["inputs"][EVENTS]))[
        "publication_proxy"
    ]
    series = [prices(pair) for pair in calendars(doc, books)]
    results = {}
    for s, key, rows, _, _ in panels(doc, proxy, markets, books):
        prior = doc["publication_proxy"][s]["results"][key]
        seq, tape = replay(
            rows, series[key == "market16"], past[s]["results"][key]["ledger"]
        )
        z = evaluate(seq, tape, PAIRS, "P", "B", "BNJK", "LAYG")
        if any(
            z[tag]["scores"][a] != prior[tag]["scores"][a]
            for a in "BNJK"
            for tag in ("all", "recent")
        ):
            raise ValueError("unmatched forecasts")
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
        raise ValueError("missing panel")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_dualleader"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
