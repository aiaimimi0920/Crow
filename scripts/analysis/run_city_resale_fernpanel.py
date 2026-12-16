"""Rebuild fernpanel from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_fernpanel import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fernblock-20261216-v1.json"
PARENT_SHA = "3e3ee344f38a7080e20ecf2ac44c52e2106c385431fca1595d0d6d0158b452fb"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FERNPANEL_PROTOCOL_20261216.md"
PROTOCOL_SHA = "44bfde9b0fafe90ce9d90ccb0ddfe6ef8837cac6436d969a9f04ad09a29d5139"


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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fernpanel"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
