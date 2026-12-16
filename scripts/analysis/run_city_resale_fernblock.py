"""Rebuild fernblock from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_fernblock import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fernslope-20261216-v1.json"
PARENT_SHA = "1ca29fd8eac90ed3626f23385e13832351626c78430100cbed827c9ff0afafe5"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FERNBLOCK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "354e9862e30e73504b42e03d6da9a8ead63580084a7ffaa6410dceefaec245c5"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    reference = read(doc, "city-resale-dipcap-20261216-v1.json")
    results = replay(panel, old, cal, doc["publication_proxy"], reference)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fernblock"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
