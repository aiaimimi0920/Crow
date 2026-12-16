"""Recheck sign, magnitude, and matched city contrasts on the fixed sales report tape."""

from .city_fold_harness import run
from .city_resale_landrelative import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-landorders-20261216-v1.json"
PARENT_SHA = "cf03f48c33f936b69d453378878bc8e3d4f2dde44450a442bb98ffd9a1d3d734"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LANDRELATIVE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "5d02028b80e18139bf212a0ecbacfa14f19df4e0dbeb672f2a50df09bdb27fb2"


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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_landrelative"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        first_sales_retrieval=doc["first_sales_retrieval"],
    )
    return out


if __name__ == "__main__":
    run(build)
