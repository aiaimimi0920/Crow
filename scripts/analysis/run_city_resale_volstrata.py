"""Recheck the prior-coverage signal within location and publication strata."""

from .city_fold_harness import run
from .city_resale_volstrata import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-volpresence-20261216-v1.json"
PARENT_SHA = "790efd0f6523a23e801aba97428aa639228a73f427e99717f44d4e8dcecab11d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_VOLSTRATA_PROTOCOL_20261216.md"
PROTOCOL_SHA = "ca554a9d25ad62d8d90b75f24d64caeeb4b60679ee508e017aff431c862c93e9"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = {
        s: replay(g, s, cal, old[s], doc["publication_proxy"][s])
        for s, g in panel.items()
    }
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_volstrata"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
