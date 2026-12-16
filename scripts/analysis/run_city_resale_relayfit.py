"""Train only on settled turn events from other cohorts."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_relayfit as fit
from .city_barometer import CITIES_NEW, NEW
from .city_deed_limit import TRAIN
from .city_fold_harness import run
from .city_resale_callpair import LEDGER, TRUST, edition
from .city_resale_springprint import unique
from .run_city_regime import _verified
from .run_city_resale_bandbridge import WAVE
from .run_city_resale_relay import reference
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-relay-20261214-v1.json"
PARENT_SHA = "a24b85f0b3742adea3812a0080473eea44f042a5745ca1e01af0d355fc77354c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RELAYFIT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "0fd2ff20696cbf25e053524854b9ad423f79661247d1b7541c977f7a9f80e9e3"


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
        index = {}
        groups = {
            k: g for g, q in proxy.items() for k in q[stage]["windows"][-1]["cities"]
        }
        other = {k: str(i) for i, group in enumerate((CITIES_NEW, NEW)) for k in group}
        for name in ("joint", "primary", "external", "market52", "market16"):
            rows = panels[name]
            reference(rows, stage, prior[name])
            if name in ("primary", "external"):
                seq = model.subset(rows, index)
            elif name == "market16":
                seq = model.replay(rows, small, other, set(other.values()))
            else:
                seq = model.replay(rows, shared, groups, TRAIN)
                if name == "joint":
                    index = {w["origin"]: w["cities"] for w in seq}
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
    return study(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA, fit)


if __name__ == "__main__":
    run(build)
