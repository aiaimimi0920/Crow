"""Rebuild bearrelay from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_bearrelay import replay
from .city_resale_leadgap import calendars
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_sizesort import sizes
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bearvintage-20261216-v1.json"
PARENT_SHA = "81168d1e71d277857bd0da6f3aad9781f97cd11a3ae7e221945256acf3cc3ae2"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BEARRELAY_PROTOCOL_20261216.md"
PROTOCOL_SHA = "2367b3c5f26748909b8681feb47f9d9d2472079ed889c699b225b8469b0dac17"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    bands = sizes(doc, books)
    fresh = [v for _, v in calendars(doc, books)]
    results = replay(panel, old, cal, doc["publication_proxy"], bands, fresh)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bearrelay"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
