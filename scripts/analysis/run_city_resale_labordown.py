"""Rebuild labordown from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_labordown import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-labor-20261216-v1.json"
PARENT_SHA = "22ab1709c561332ba42525bef7b99c88b68dd100e92cba98c844917b25094739"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LABORDOWN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "0367356b5056597c544455d4ec0ae8e183cf47fa050bc1d508615769be022f88"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    span, mirror = [
        read(doc, "city-resale-" + j + "-20261216-v1.json")
        for j in ("dipspan", "dipmirror")
    ]
    results = replay(panel, old, cal, doc["publication_proxy"], span, mirror)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_labordown"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
