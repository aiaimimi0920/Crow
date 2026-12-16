"""Measure the balance of newly reversed calls on both historical issue clocks."""

from .city_fold_harness import run
from .city_resale_dipmargin import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-dipquant-20261216-v1.json"
PARENT_SHA = "1cc1ee627aa86ca15c30ecb4c3570cb1d0344c5df88aa3db361d8ea19a6271a5"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DIPMARGIN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "fe4bc2135249deab94a4001dd9146c4a4c78ea99aadb296833647a1e5e912ed6"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = replay(panel, old, cal, doc["publication_proxy"])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_dipmargin"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
