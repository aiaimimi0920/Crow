"""Reproduce both issuance stages and assess the seasonality control."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_askpress import LOCAL
from .city_resale_signrefill import CITY, histories, sources
from .city_resale_signseason import PAIRS, ceiling, replay
from .run_city_regime import _verified
from .run_city_resale_askpress import PARENT as EVENTS
from .run_city_resale_askpress import evaluate
from .run_city_resale_peakcover import panels
from .run_city_resale_signeddepth import history
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-askpress-20261215-v1.json"
PARENT_SHA = "45ac80471e239a4a5d4f3d73851874dd2ff07f2827c9aaccdfad6fa24cace428"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SIGNSEASON_PROTOCOL_20261215.md"
PROTOCOL_SHA = "ab5c8feb3ef2fe062f1781d92da9145d0d0bbdffa3657ffcaf5190de94687af8"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    events = json.loads(_verified(OUTPUT_ROOT / EVENTS, doc["inputs"][EVENTS]))[
        "publication_proxy"
    ]
    data = history(doc)[0].copy()
    data[CITY] = histories(data[CITY], sources())["S"]
    results = {}
    for s, key, rows, _, _ in panels(doc, proxy, markets, books):
        prior = events[s]["results"][key]
        seq, tape, gz = replay(rows, prior["ledger"], data)
        stats = evaluate(seq, tape, PAIRS, "S", "F", "FBJKN", "YX")
        if any(
            stats[tag]["scores"][a] != prior[tag]["scores"][a]
            for tag in ("all", "recent")
            for a in "FBJKN"
        ):
            raise ValueError("changed reference")
        stats.update(
            gz=gz,
            ceiling=ceiling(tape),
            stripped=ceiling(
                [
                    e
                    for e in tape
                    if e["origin"][:7] != "2024-06" and e["origin"] < "2025-12"
                ]
            ),
        )
        g = results.setdefault(s, {"results": {}, "checks": {}})
        g["results"][key] = stats
        if key in ("joint", "primary"):
            g["checks"][key] = stats["passes"]
        if key == "joint":
            for k in LOCAL:
                g["checks"][k] = stats["all"]["by_city"][k]["S-F"]["net"] > 0
            g["checks"]["gz"] = gz["S"]["net"] > 0 and gz["S"]["mae_delta_pp"] <= 0
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panel")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_signseason"
    )
    out["news_available_at"] = doc["news_available_at"]
    return out


if __name__ == "__main__":
    run(build)
