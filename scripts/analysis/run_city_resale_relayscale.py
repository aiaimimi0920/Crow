"""Calibrate both the frozen A and bridge X with as-issued gain predictions."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_callpair import LEDGER, TRUST, edition
from .city_resale_relayscale import accepted, evaluate, replay, unique
from .run_city_regime import _verified
from .run_city_resale_bandbridge import WAVE
from .run_city_resale_banduncensor import PARENT as BRIDGE
from .run_city_resale_relay import reference
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-relayfit-20261214-v1.json"
PARENT_SHA = "da39aaf18976efc2059c988e1722a41273add498d55b6e36f9abeed9fb48ba69"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RELAYSCALE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "7bcc16cfd405f1ceb0fabc88d490009fbe4c919960d6217a0227e2b800486030"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA

    def read(name):
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))[
            "publication_proxy"
        ]

    ledger, trust, wave, base = map(read, (LEDGER, TRUST, WAVE, BRIDGE))
    bands = sizes(doc, books)
    result = {}
    early = {}
    for stage in ("initial", "revision"):
        panels = edition(
            stage, proxy, markets, books, bands, ledger[stage], trust[stage]
        )
        prior = {**wave[stage]["results"], **wave[stage]["transfer"]}
        stats = {}
        for name, rows in panels.items():
            reference(rows, stage, prior[name])
            if stage == "initial":
                early[name] = {
                    w["origin"]: {
                        k: c["forecast_pct"]["A"] for k, c in w["cities"].items()
                    }
                    for w in rows
                }
            anchor = base[stage]["results"][name] if stage == "revision" else None
            scores = doc["publication_proxy"][stage]["results"][name]
            stats[name] = evaluate(
                replay(rows, scores, anchor, early[name]), scores, anchor
            )
        result[stage] = {"results": stats, "checks": {}}
    for name in result["initial"]["results"]:
        tape = [
            row
            for q in result.values()
            for row in q["results"][name]["all"]["audit"]["ledger"]
        ]
        for q in result.values():
            z = q["results"][name]
            z["unique"] = unique(tape)
            q["checks"][name] = accepted(z)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_relayscale"
    )


if __name__ == "__main__":
    run(build)
