"""Rebuild fernprior from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_fernprior import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fernjack-20261216-v1.json"
PARENT_SHA = "ff564947aceb1fbc48cebb270c13d9400f7e726b49f0c15703ca8b7880c0a4bb"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FERNPRIOR_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4e3f67357336d28dce734796a2a03e5995c8e302b2e55844207435480367c35c"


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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fernprior"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
