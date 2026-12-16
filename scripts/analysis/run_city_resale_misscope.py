"""Rebuild JOINTGUARD and inspect errors without changing any forecasts."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_signedlad as lad
from .city_barometer import CITIES_NEW, NEW
from .city_deed_limit import TRAIN
from .city_fold_harness import run
from .city_resale_callpair import LEDGER, TRUST, edition
from .city_resale_jointguard import join
from .city_resale_misscope import evaluate, peer_book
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

PARENT = "city-resale-jointguard-20261214-v1.json"
PARENT_SHA = "97363352e52b5b29edceaf895e6a820623e5f1b823cc3549f055d9ac3c3f48c0"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MISSCOPE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "1b2c24e0a788a294e9ae973cc851fb6a2ffff20d253b28592440fca751d8fae6"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA

    def read(name):
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))

    ledger, trust, base, fit, wave = (
        read(k)["publication_proxy"] for k in (LEDGER, TRUST, BRIDGE, FIT, WAVE)
    )
    bands = sizes(doc, books)
    result = {}
    early = {}
    other = {k: str(i) for i, group in enumerate((CITIES_NEW, NEW)) for k in group}
    series = [
        {**a, "sales": b["sales"]}
        for a, b in zip(read(FACTS)["sources"], reports(doc), strict=True)
    ]
    for stage in ("initial", "revision"):
        panels = edition(
            stage, proxy, markets, books, bands, ledger[stage], trust[stage]
        )
        groups = {
            k: g for g, q in proxy.items() for k in q[stage]["windows"][-1]["cities"]
        }
        stats = {}
        prior_wave = {**wave[stage]["results"], **wave[stage]["transfer"]}
        index = {}
        main = {}
        for name in ("joint", "primary", "external", "market52", "market16"):
            rows = panels[name]
            reference(rows, stage, prior_wave[name])
            if stage == "initial":
                early[name] = {
                    w["origin"]: {
                        k: c["forecast_pct"]["A"] for k, c in w["cities"].items()
                    }
                    for w in rows
                }
            anchor = base[stage]["results"][name] if stage == "revision" else None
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
            merged = join(seq, levels)
            if name == "joint":
                main = peer_book(merged)
            peers = peer_book(merged) if name.startswith("market") else main
            prior = doc["publication_proxy"][stage]["results"][name]
            stats[name] = evaluate(merged, peers, prior)
        result[stage] = {"results": stats, "checks": {"diagnostic_only": False}}
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_misscope"
    )


if __name__ == "__main__":
    run(build)
