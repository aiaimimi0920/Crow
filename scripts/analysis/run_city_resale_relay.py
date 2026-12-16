"""Shared paired-edition harness for post-turn tests against N, A and W."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_relay as relay
from .city_fold_harness import project, run
from .city_resale_bandbridge import restore
from .city_resale_callpair import LEDGER, TRUST, edition
from .city_resale_springprint import unique
from .run_city_regime import _verified
from .run_city_resale_bandbridge import WAVE
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-springbreadth-20261214-v1.json"
PARENT_SHA = "4b095a9742302b4683d5033d2b77be5a4128b0cd493e1dcf26db282b544a32ae"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RELAY_PROTOCOL_20261214.md"
PROTOCOL_SHA = "0bbef3f895c37b6b609be8e206526329763ffebb259d747b4105d7076dce3a8d"


def reference(rows, stage, prior):
    moves = {}
    if stage == "revision":
        records = prior["all"]["audit"]["wave"]["records"]
        moves = {(t, k): restore(n, peak, tag) for t, k, n, peak, _, tag, _ in records}
        if len(moves) != len(records):
            raise ValueError("duplicate reversal")
    for row in rows:
        for k, c in row["cities"].items():
            a = c["forecast_pct"]["A"]
            w = -a / 2 if moves.pop((row["origin"], k), False) else a
            row["cities"][k] = project(c, {**c["forecast_pct"], "W": w})
    if moves:
        raise ValueError("unmatched reversal")


def study(parent, digest, protocol, protocol_sha, model):
    doc, proxy, markets, books = corrected(parent, digest, protocol, protocol_sha)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][protocol] = protocol_sha

    def read(name):
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))[
            "publication_proxy"
        ]

    ledger, trust, wave = map(read, (LEDGER, TRUST, WAVE))
    bands = sizes(doc, books)
    result = {}
    for stage in ("initial", "revision"):
        panels = edition(
            stage, proxy, markets, books, bands, ledger[stage], trust[stage]
        )
        prior = {**wave[stage]["results"], **wave[stage]["transfer"]}
        base = doc["publication_proxy"][stage]["results"]
        shared = {w["origin"]: model.signals(w, books[False]) for w in panels["joint"]}
        small = {w["origin"]: model.signals(w, books[True]) for w in panels["market16"]}
        stats = {}
        for name, rows in panels.items():
            reference(rows, stage, prior[name])
            seq = model.replay(rows, small if name == "market16" else shared)
            stats[name] = model.evaluate(seq, base[name])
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
            q["checks"][name] = model.accepted(z)
    return receipt(
        doc, result, parent, digest, protocol_sha, model.__name__.split(".")[-1]
    )


def build():
    return study(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA, relay)


if __name__ == "__main__":
    run(build)
