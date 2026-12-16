"""Check the overlap of X and mortgage protection with sales evidence."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_callpair import LEDGER, TRUST, edition
from .city_resale_relayscale import replay as original
from .city_resale_springprint import unique
from .city_resale_zoneloan import accepted, evaluate, replay
from .run_city_regime import _verified
from .run_city_resale_bandbridge import WAVE
from .run_city_resale_banduncensor import PARENT as BRIDGE
from .run_city_resale_pipeline import FACTS
from .run_city_resale_relay import reference
from .run_city_resale_relayscale import PARENT as FIT
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_zoneflow import reports

PARENT = "city-resale-zoneflip-20261214-v1.json"
PARENT_SHA = "36ffbeaee8f0d38405075b1c5c75a70c3c4404ddfda0cff216250ff615279ed0"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ZONELOAN_PROTOCOL_20261214.md"
PROTOCOL_SHA = "478a647c91a1dbcd751f49bae25172fef655ec0d3e9fc01bc8e4542c3dc87952"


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
    fit = read(FIT)
    loan = read("city-resale-loanback-20261214-v1.json")
    base_reports = json.loads(_verified(OUTPUT_ROOT / FACTS, doc["inputs"][FACTS]))[
        "sources"
    ]
    series = [
        {**a, "sales": b["sales"]}
        for a, b in zip(base_reports, reports(doc), strict=True)
    ]
    for stage in ("initial", "revision"):
        panels = edition(
            stage, proxy, markets, books, bands, ledger[stage], trust[stage]
        )
        prior = {**wave[stage]["results"], **wave[stage]["transfer"]}
        stats = {}
        ref = {**loan[stage]["results"], **loan[stage]["transfer"]}
        for name in ("joint", "primary", "external", "market52", "market16"):
            rows = panels[name]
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
            calls = original(rows, fit[stage]["results"][name], anchor, early[name])
            seq = replay(calls, series, early[name], stage == "revision")
            stats[name] = evaluate(seq, scores, ref[name])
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
            q["checks"][name] = (
                accepted(z)
                if q is result["revision"]
                else all(
                    z[p]["scores"]["S"] == z[p]["scores"]["X"]
                    for p in ("all", "recent")
                )
            )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_zoneloan"
    )


if __name__ == "__main__":
    run(build)
