"""Rebuild fernclock from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_fernclock import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fernfold-20261216-v1.json"
PARENT_SHA = "6f5f6901b51a6f2af18b6e50d9f6a94cf5500d5b79f813dc1ed7b21bfe3cbca1"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FERNCLOCK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4f705f04956fd5a63cfc807f1a097a96c02ff517ec7b8a99f8edeeeeefbd1ff1"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    reference = read(doc, "city-resale-dipcap-20261216-v1.json")
    base = read(doc, "city-resale-turnfern-20261216-v1.json")
    results = replay(panel, old, cal, base, reference)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fernclock"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
