"""Run local season comparisons without backdating newly disclosed company counts."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_gtvearly as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_gtv import REGISTER
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-gtv-20261216-v1.json"
PARENT_SHA = "a06e3d152a78b0f852d74e730f773a0e25c09ec7b1d3e615393475d912af1caa"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_GTVEARLY_PROTOCOL_20261216.md"
PROTOCOL_SHA = "cec971bfa97f2c4cccef6381b4dcff3d7b3ea496c91a5ef50e4f673643519115"
PRIOR = "city-resale-demandline-20261215-v1.json"


def study(g, cal, histories, reports, lag):
    tape = model.replay(g, histories, reports, lag)
    z = score(g, tape, cal)
    z["events"] = {w["origin"]: w["events"] for w in tape if w["events"]}
    z["local"] = {k: model.detail(tape, k) for k in histories}
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    book = json.loads(_verified(OUTPUT_ROOT / REGISTER, doc["inputs"][REGISTER]))[
        "registrations"
    ]
    histories = model.local_books(book, read(doc, PRIOR)["initial"]["windows"])
    results = {}
    for stage, g in read(doc, PANEL).items():
        reports = doc["publication_proxy"][stage]["signal"]["primary"]["reports"]
        z = results[stage] = study(g, cal, histories, reports, 0)
        z["delay"] = study(g, cal, histories, reports, 1)
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_gtvearly"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        first_gtv_retrieval=doc["first_gtv_retrieval"],
    )
    return out


if __name__ == "__main__":
    run(build)
