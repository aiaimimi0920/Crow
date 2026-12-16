"""Rebuild dipcap from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_dipcap import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-dipspan-20261216-v1.json"
PARENT_SHA = "2fa46b2be02bc367e54cf830bcd1fe37b1d70aa1f0c50c3b143da666fc96ba83"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DIPCAP_PROTOCOL_20261216.md"
PROTOCOL_SHA = "39ad9d854e740095f61336bd976e1fe20fe1a101f0e63d3700210595d641cc6b"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    mirror = read(doc, "city-resale-dipmirror-20261216-v1.json")
    results = replay(panel, old, cal, doc["publication_proxy"], mirror)
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_dipcap")
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
