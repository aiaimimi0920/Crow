"""Rebuild fernpeer from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_fernpeer import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fernrank-20261216-v1.json"
PARENT_SHA = "52f9312fcd4d74df5d9d85a1f895f0b9ed248d1f03cb156b8fe50abd39f9c52d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FERNPEER_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4f3dd6362261e0bf747e74f46b010194b4f9418b86f5dc83fc6f81934d60a4ef"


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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fernpeer"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
