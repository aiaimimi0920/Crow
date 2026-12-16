"""Merge the provenance of two previously frozen branches and verify all inputs."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_bandbridge import accepted, evaluate
from .city_resale_callpair import paired_calls
from .run_city_regime import _verified
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bandrefresh-20261214-v1.json"
PARENT_SHA = "53514e07600eff6ca8302f207ae3d2a68e6f7af32f5acb802606bf9b0472883a"
WAVE = "city-resale-switchwave-20261214-v1.json"
WAVE_SHA = "65d8fdb22ba67c90480fa2b4e999c8125527d50332eb44e7376365222532b4d9"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANDBRIDGE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "f2da4e12be82fea7a3ff68cbea1735103d13bb11a6e469301c459103931608d4"


def merge(doc, wave):
    for section, root in (
        ("sources", ROOT),
        ("code_sha256", ROOT),
        ("inputs", OUTPUT_ROOT),
    ):
        for path, h in wave[section].items():
            if path in doc[section]:
                if doc[section][path] != h:
                    raise ValueError("incompatible frozen sources")
            else:
                _verified(root / path, h)
                doc[section][path] = h


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    wave = json.loads(_verified(OUTPUT_ROOT / WAVE, WAVE_SHA))
    if any(
        v["windows"]
        for branch in (doc, wave)
        for g in branch["retrieval"].values()
        for v in g.values()
    ):
        raise ValueError("review actual retrieval clock")
    merge(doc, wave)
    doc["inputs"][WAVE] = WAVE_SHA
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    panels = paired_calls(doc, proxy, markets, books)
    old = wave["publication_proxy"]["revision"]
    controls = {**old["results"], **old["transfer"]}
    source = doc["publication_proxy"]["revision"]["results"]
    results = {
        name: evaluate(rows, source[name], controls[name])
        for name, rows in panels.items()
    }
    output = {
        "results": results,
        "checks": {name: accepted(z) for name, z in results.items()},
    }
    return receipt(
        doc,
        {"revision": output},
        PARENT,
        PARENT_SHA,
        PROTOCOL_SHA,
        "city_resale_bandbridge",
    )


if __name__ == "__main__":
    run(build)
