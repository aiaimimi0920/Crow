"""Rebuild synthsize from verified inputs on the historical publication clock."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_synthsize import replay
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_sizesort import sizes
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-synthturn-20261216-v1.json"
PARENT_SHA = "3208589f69469e63a839dc8bc9239d3dd14a944417d4ab32fe210c9cef863bf5"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SYNTHSIZE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4f1d9eda18771d3fa642f4be17b80fbbc07dda3fd03791bab66fff8eaf440614"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    left, right = sizes(doc, books)
    if left.keys() != right.keys() or any(
        left[m].keys() & right[m].keys() for m in left
    ):
        raise ValueError("invalid size coverage")
    bands = {m: left[m] | right[m] for m in left}
    box = "city-resale-chainbox-20261216-v1.json"
    bounds = json.loads(_verified(OUTPUT_ROOT / box, doc["inputs"][box]))["log_bounds"]
    refs = [
        read(doc, "city-resale-" + j + "-20261216-v1.json")
        for j in ("synthgap", "dipspan", "dipmirror")
    ]
    results = replay(panel, old, cal, doc["publication_proxy"], *refs, bands, bounds)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_synthsize"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
