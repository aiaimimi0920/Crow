"""Join only publication-proxy volumes available before each initial issue."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_pulse import select
from .city_resale_volhold import replay, volumes
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_pulse import SOURCE
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-whreach-20261216-v1.json"
PARENT_SHA = "7736c7746b52208724bd44c10e7bff5de0c85a01a43e416fde336cfb92ddac49"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_VOLHOLD_PROTOCOL_20261216.md"
PROTOCOL_SHA = "0b3d7d13214fffb184dca6b600184d256ae999c94095b077d89d88e1deae3361"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")

    def record(name):
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))

    cal, _ = sources(doc, books)
    district = doc["publication_proxy"]["initial"]["0"]["states"]
    bj = record("city-resale-fundsign-20261216-v1.json")["registrations"]
    sz = read(doc, "city-resale-demandline-20261215-v1.json")["initial"]["windows"]
    weekly = select(json.loads(_verified(ROOT / SOURCE, doc["sources"][SOURCE])))
    monthly = record("city-resale-monthly-20261214-v1.json")["monthly"]
    source = volumes(district, bj, sz, weekly, monthly)
    results = replay(
        read(doc, PANEL), read(doc, LAYER), cal, source, doc["publication_proxy"]
    )
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_volhold")
    out.update(post_hoc=True, independent_city_verified=False, volumes=source)
    return out


if __name__ == "__main__":
    run(build)
