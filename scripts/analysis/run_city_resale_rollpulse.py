"""Rebuild rollpulse from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_rollpulse import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-rollcore-20261216-v1.json"
PARENT_SHA = "7a3e521200c4536bdfa5efa0a66449e6143749a2db818bd7c81f56e1e89f869d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ROLLPULSE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "3608c32557ed0d834fe438978484f2f6ddbb56dc6b2ed7f25d6ecf90e86f8cc5"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = replay(
        panel, old, cal, read(doc, "city-resale-rollpath-20261216-v1.json")
    )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_rollpulse"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
