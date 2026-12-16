"""Rebuild ageturn from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_ageturn import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-agecap-20261216-v1.json"
PARENT_SHA = "56ccff528fb59216087a92e98a5bb9caca3edfbcc504152b8a01bd968d2095dc"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_AGETURN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "5a796ba9b9d05fba0990f3db6c321ec7d7108b9fd45a35cea0d9a7e73902a5cd"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    pool = read(doc, "city-resale-agepool-20261216-v1.json")
    results = replay(panel, old, cal, doc["publication_proxy"], pool)
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_ageturn")
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
