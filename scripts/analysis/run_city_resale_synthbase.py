"""Rebuild synthbase from verified inputs on the historical publication clock."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_synthbase import replay
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_volnull import PARENT as VOLUME

PARENT = "city-resale-synthfold-20261216-v1.json"
PARENT_SHA = "e7f72a5b1b0a6b26f6a73acd5310005e07ddc2dfe8228739f2b74b847c3265ec"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SYNTHBASE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "2176fc1063f7fc32b99628126a72b165a8efa273e672d660a266b073bd4818a0"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    volumes = json.loads(_verified(OUTPUT_ROOT / VOLUME, doc["inputs"][VOLUME]))[
        "volumes"
    ]
    results = replay(panel, old, cal, doc["publication_proxy"], volumes)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_synthbase"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
