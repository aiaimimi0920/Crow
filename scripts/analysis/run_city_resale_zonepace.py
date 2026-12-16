"""Check for changes in relative sales growth after accounting for price signals."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_barometer import CITIES_NEW, NEW
from .city_deed_limit import TRAIN
from .city_fold_harness import run
from .city_resale_callpair import LEDGER, TRUST, edition
from .city_resale_relayscale import replay as original
from .city_resale_springprint import unique
from .city_resale_zonepace import accepted, evaluate, replay, subset
from .run_city_regime import _verified
from .run_city_resale_bandbridge import WAVE
from .run_city_resale_banduncensor import PARENT as BRIDGE
from .run_city_resale_relay import reference
from .run_city_resale_relayscale import PARENT as FIT
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_zoneflow import reports

PARENT = "city-resale-zoneflow-20261214-v1.json"
PARENT_SHA = "c45d488a6a1e450c3e58de8943ff1e2be2abe2330f0faa24ba57da67b40e257d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ZONEPACE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "dcedbd9fbd623417c7853a7b78bc479a461a312ac83f2d4d03729169d4993677"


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
    series = reports(doc)
    other = {k: str(i) for i, group in enumerate((CITIES_NEW, NEW)) for k in group}
    for stage in ("initial", "revision"):
        panels = edition(
            stage, proxy, markets, books, bands, ledger[stage], trust[stage]
        )
        prior = {**wave[stage]["results"], **wave[stage]["transfer"]}
        stats = {}
        groups = {
            k: g for g, q in proxy.items() for k in q[stage]["windows"][-1]["cities"]
        }
        index = {}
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
            if name in ("primary", "external"):
                seq = subset(calls, index)
            elif name == "market16":
                seq = replay(calls, books[True], other, set(other.values()), series)
            else:
                seq = replay(calls, books[False], groups, TRAIN, series)
                if name == "joint":
                    index = {w["origin"]: w for w in seq}
            stats[name] = evaluate(seq, scores)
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
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_zonepace"
    )


if __name__ == "__main__":
    run(build)
