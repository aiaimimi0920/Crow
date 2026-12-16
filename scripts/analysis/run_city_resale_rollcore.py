"""Rebuild rollcore from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_rollcore import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-rollpath-20261216-v1.json"
PARENT_SHA = "be4931d9bb3be54f6bb1e8383982d554f339abbca793fb82df9433c18158cad1"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ROLLCORE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "eaf7aa3498838f45c36d74df81d4053f6feb3665c638f59c26e59944c8891cef"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = replay(panel, old, cal, doc["publication_proxy"])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_rollcore"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
