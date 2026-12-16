"""Rebuild devgap from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_devgap import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-devquote-20261216-v1.json"
PARENT_SHA = "f83ddfcf86c057987c62bf09b8faade0692b2922f2cd28b344a54548d7f7e059"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEVGAP_PROTOCOL_20261216.md"
PROTOCOL_SHA = "feeea8677bb4a1bc657516227d12dacb3cf6b20d457989831907bf68705f0d80"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = replay(panel, old, cal, doc["publication_proxy"])
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_devgap")
    out.update(post_hoc=True, independent_city_verified=False)
    out["earliest_developer_retrieval"] = doc["earliest_developer_retrieval"]
    return out


if __name__ == "__main__":
    run(build)
