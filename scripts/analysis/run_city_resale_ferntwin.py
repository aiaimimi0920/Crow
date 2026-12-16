"""Rebuild ferntwin from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_ferntwin import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fernpanel-20261216-v1.json"
PARENT_SHA = "d406245d2d3961ed3a7ea4b3ec389d0932d3b21ce073e2908036e3269e011cfd"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FERNTWIN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "f9ab59f5e491654b351f7970e292acb3083a4cb43bb1626484aef62cd6ebaeef"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    reference = read(doc, "city-resale-dipcap-20261216-v1.json")
    twin = read(doc, "city-resale-votetwin-20261215-v1.json")
    results = replay(panel, old, cal, doc["publication_proxy"], reference, twin)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_ferntwin"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
