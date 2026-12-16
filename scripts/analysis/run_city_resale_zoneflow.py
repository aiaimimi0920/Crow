"""Replay frozen calls with only sales disclosures available before issue."""

import json
from datetime import datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_callpair import LEDGER, TRUST, edition
from .city_resale_relayscale import replay as original
from .city_resale_springprint import unique
from .city_resale_zoneflow import accepted, evaluate, replay
from .run_city_regime import _verified
from .run_city_resale_bandbridge import WAVE
from .run_city_resale_banduncensor import PARENT as BRIDGE
from .run_city_resale_pipeline import FACTS, FACTS_SHA
from .run_city_resale_relay import reference
from .run_city_resale_relayscale import PARENT as FIT
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_zoneflow_source import (
    ISOLATED,
    PROTOCOL,
    PROTOCOL_SHA,
    UNITS,
    validate,
)

PARENT = "city-resale-breach-20261214-v1.json"
PARENT_SHA = "d2252d158426ccfedd5824f21119b9a7e10374e59fcf3afaf2807d5cbaaa7ea5"
SOURCE = "city-resale-zoneflow-source-20261214-v1.json"
SOURCE_SHA = "80ce1322923c73e032643d8ec8c0dd16eec2b5a8fe61392793dad6776e52bd07"


def reports(doc):
    facts = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    script = "scripts/analysis/run_city_resale_zoneflow_source.py"
    _verified(ROOT / script, facts["script_sha256"])
    if (
        facts["parent_sha256"] != FACTS_SHA
        or doc["inputs"][FACTS] != FACTS_SHA
        or facts["protocol_sha256"] != PROTOCOL_SHA
        or facts["units"] != UNITS
        or facts["historical_vintage_verified"]
    ):
        raise ValueError("changed regional sales provenance")
    base = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    for a, b in zip(facts["sources"], base["sources"], strict=True):
        if (
            any(
                a[k] != b[k]
                for k in (
                    "source_url",
                    "observation_month",
                    "public_by_day",
                    "snapshot_sha256",
                )
            )
            or a["excluded"] != ISOLATED.get(b["observation_month"])
            or bool(a["excluded"]) != (a["sales"] is None)
            or datetime.fromisoformat(facts["input_available_at"])
            < datetime.fromisoformat(b["input_available_at"])
        ):
            raise ValueError("mismatched release")
        if a["sales"] is not None:
            validate(a["sales"], b["sales_value_yoy_tenths"])
    doc["inputs"][SOURCE] = SOURCE_SHA
    doc["code_sha256"][script] = facts["script_sha256"]
    return facts["sources"]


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
    for stage in ("initial", "revision"):
        panels = edition(
            stage, proxy, markets, books, bands, ledger[stage], trust[stage]
        )
        prior = {**wave[stage]["results"], **wave[stage]["transfer"]}
        stats = {}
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
            seq = replay(calls, series)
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
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_zoneflow"
    )


if __name__ == "__main__":
    run(build)
