"""Rebuild synthgate from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_synthgate import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-synthflow-20261216-v1.json"
PARENT_SHA = "eab1b4f3d2ed579bb35f9bef0468d65cd1dfa07541ba9f9a39eb1551107c3cc6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SYNTHGATE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "c6bead64944c99eec4bfb7037addb4fe6cf8f98dd80fa2a93ce16ef730bedca0"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    previous, fold = [
        read(doc, "city-resale-" + j + "-20261216-v1.json")
        for j in ("synthshock", "synthfold")
    ]
    results = replay(panel, cal, previous, fold)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_synthgate"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
