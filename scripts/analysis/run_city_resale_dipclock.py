"""Rebuild dipclock from verified inputs on the historical publication clock."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_citybank_source import FACTS
from .city_resale_dipclock import replay
from .city_resale_pulse import select
from .city_resale_unitmix import gz_rows, wh_rows
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_pulse import SOURCE
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-dipcarry-20261216-v3.json"
PARENT_SHA = "7b7820f7367ab4f144bed531b8da807dbcd08dfb69147a110ea1b3fc7608e11c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DIPCLOCK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "1bbd06e321a30ec703fb22391c9e05d8e1b6ea3d227336e518b447a39c92511d"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)

    def record(name):
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))

    def source(name):
        return json.loads(_verified(ROOT / name, doc["sources"][name]))

    banks = source(FACTS)
    if (
        min(
            v["retrieved"][:10]
            for b in banks["banks"].values()
            for v in b["raw"].values()
        )
        <= panel["initial"]["windows"][-1]["origin"]
    ):
        raise ValueError("review quote retrieval dates")
    activity = (
        record("city-resale-volhold-20261216-v1.json")["volumes"],
        select(source(SOURCE)),
        record("city-resale-monthly-20261214-v1.json")["monthly"],
        read(doc, "city-resale-whreach-20261216-v1.json")["initial"]["0"]["states"],
        {"武汉": wh_rows(doc), "广州": gz_rows(doc)},
    )
    results = replay(panel, old, cal, doc["publication_proxy"], banks, activity)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_dipclock"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
