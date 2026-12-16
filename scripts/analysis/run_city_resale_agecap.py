"""Rebuild agecap from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_agecap import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-agepool-20261216-v1.json"
PARENT_SHA = "26b02bdc7f4b38087561a9510e867cc45297223d29fea30a4474a70f8b716f29"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_AGECAP_PROTOCOL_20261216.md"
PROTOCOL_SHA = "2f16b247e514971a3a08309c1288838f2691c98547c19aef460e3195a96bace8"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = replay(panel, old, cal, doc["publication_proxy"])
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_agecap")
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
