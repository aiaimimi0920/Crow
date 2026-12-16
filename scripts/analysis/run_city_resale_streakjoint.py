"""Paired validation by origin, preserving the initial issue separately."""

from . import city_resale_streakjoint as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-streaklayer-20261216-v1.json"
PARENT_SHA = "03176e1be71fc2eddfc718b3aa8b80d0dd2e58b6b1258d8ca3dba841e4e72add"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_STREAKJOINT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4d3d45fb1cdd71190fdea1fd8a3967bb7d88c8cb64a75d589b48a08143289dce"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    groups, events = model.evaluate(read(doc, PANEL), doc["publication_proxy"], cal)
    results = {
        "paired": {
            "groups": groups,
            "events": events,
            "checks": {
                "relay": all(g[b]["stable"] for g in groups.values() for b in "JA"),
                "hold": all(g["H"]["stable"] for g in groups.values()),
                "independent": False,
            },
        }
    }
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_streakjoint"
    )
    out.update(
        independent_city_verified=False,
        post_hoc=True,
        kind="city_resale_streakjoint_v2",
        supersedes_sha256="9ca994ce00d641781b075707e6c5d0d1281ab40a67bbf2a5d19c6fb2f88dd8d0",
    )
    return out


if __name__ == "__main__":
    run(build)
