"""Rebuild bullmix from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_bullmix import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import inputs, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bullrelease-20261216-v1.json"
PARENT_SHA = "8c1d7d369cea41d5bafc94c32c807021ebd7b21ac87e1058500eaa0d3d477161"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BULLMIX_PROTOCOL_20261216.md"
PROTOCOL_SHA = "f5bbc6cf7f1d31b3bec163845d0028ca69262ec0962e74c48ea55b7476fb30ba"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, paths, _ = inputs(doc)
    old = read(doc, LAYER)
    results = replay(panel, old, cal, doc["publication_proxy"], paths)
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bullmix")
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
