"""Rebuild turnfern from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_turnfern import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-ageturn-20261216-v1.json"
PARENT_SHA = "2d61d25c223f9a02ceddee70ffc92ad18298ce6911a2443dcb1fd26efd5110bf"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TURNFERN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "f7dc943c38211b46e349ab5332ba2fe7b90e847732be1dfe3908db6d032ce37b"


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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_turnfern"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
