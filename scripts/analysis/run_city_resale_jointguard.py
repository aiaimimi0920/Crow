"""Rebuild both parents at their original clocks and audit the combined forecasts."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_signedlad as lad
from .city_barometer import CITIES_NEW, NEW
from .city_deed_limit import TRAIN
from .city_fold_harness import run
from .city_resale_callpair import LEDGER, TRUST, edition
from .city_resale_jointguard import checks, evaluate, join
from .city_resale_relayscale import replay as original
from .city_resale_zoneloan import replay
from .run_city_regime import _verified
from .run_city_resale_bandbridge import WAVE
from .run_city_resale_banduncensor import PARENT as BRIDGE
from .run_city_resale_pipeline import FACTS
from .run_city_resale_relay import reference
from .run_city_resale_relayscale import PARENT as FIT
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_zoneflow import reports

PARENT = "city-resale-zoneloan-20261214-v1.json"
PARENT_SHA = "b33062acf1fc47f94c9f0a15eeb6701ca1e39900138c3e10b184ccfa1c39a0a1"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_JOINTGUARD_PROTOCOL_20261214.md"
PROTOCOL_SHA = "5e2088737bd25a08b9ec8d4ddebddc6b3b63afe92ec84bf11c8730e41aa6e61c"
LEVEL = "city-resale-signedlad-20261214-v2.json"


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
    prior_level = json.loads(_verified(OUTPUT_ROOT / LEVEL, doc["inputs"][LEVEL]))
    other = {k: str(i) for i, group in enumerate((CITIES_NEW, NEW)) for k in group}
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
            seq = replay(calls, series, early[name], stage == "revision")
            if name in ("primary", "external"):
                levels = lad.subset(calls, index)
            elif name == "market16":
                levels = lad.replay(calls, books[True], other, set(other.values()))
            else:
                levels = lad.replay(calls, books[False], groups, TRAIN)
                if name == "joint":
                    index = {w["origin"]: w["cities"] for w in levels}
            level_scores = prior_level["publication_proxy"][stage]["results"][name]
            z = evaluate(join(seq, levels), scores, level_scores)
            z["gates"] = checks(
                z, stage == "revision", doc["passed"] and prior_level["passed"]
            )
            stats[name] = z
        result[stage] = {
            "results": stats,
            "checks": {n: all(z["gates"].values()) for n, z in stats.items()},
        }
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_jointguard"
    )


if __name__ == "__main__":
    run(build)
