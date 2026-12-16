"""Rebuild ferngrid from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_ferngrid import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-ferntwin-20261216-v1.json"
PARENT_SHA = "77f999ca73df117032d7d16f7adb341ae3df94761a35aa4c406d1db6d2fbdc0a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FERNGRID_PROTOCOL_20261216.md"
PROTOCOL_SHA = "a18f8a2851a2d0f61f30669fc3a03bed233340aa0282492ec18f7f06958a33e0"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    reference = read(doc, "city-resale-fernpanel-20261216-v1.json")
    twin = read(doc, "city-resale-votetwin-20261215-v1.json")
    results = replay(panel, old, cal, doc["publication_proxy"], reference, twin)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_ferngrid"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
