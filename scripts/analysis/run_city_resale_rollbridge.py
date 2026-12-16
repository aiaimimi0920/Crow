"""Rebuild rollbridge from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_rollbridge import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-ferngrid-20261216-v1.json"
PARENT_SHA = "505303849e13cb708fa178adeff58392cccde2b0096bf7397a1a84ac5fc5029d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ROLLBRIDGE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "38c9c39501603c2df62a15ddba88aa48d1d180ab41a31f7b66ba5c8543adf527"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    reference = read(doc, "city-resale-dipcap-20261216-v1.json")
    results = replay(
        panel, old, cal, read(doc, "city-resale-fernpanel-20261216-v1.json"), reference
    )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_rollbridge"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
