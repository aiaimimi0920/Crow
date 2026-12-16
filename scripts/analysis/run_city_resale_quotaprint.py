"""Replay post-announcement confirmations, separate from direct reversals."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_quotaprint as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-quotaecho-20261216-v1.json"
PARENT_SHA = "e4a3932cb4e3224794fe81fc11a7dd953215ddc388d72e83bcd40fddb3e0547b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_QUOTAPRINT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "1f69fcb90577589283759ebfb4763fe3bce6563357fe492a9f3491053248aa95"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)

    def old(key):
        name = f"city-resale-{key}-20261214-v1.json"
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))

    events = model.merge(old("edict")["events"], old("clamp"), doc["events"])
    results = {}
    for stage, g in panel.items():
        tape = model.replay(g, stage, cal, books, events)
        z = results[stage] = score(g, tape, cal)
        z["policy"] = model.audit(tape)
        for key in ("early", "later", "other"):
            arms = z["policy"][key]["arms"]
            z["checks"][key] = arms["P"][1] > max(0, arms["D"][1])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_quotaprint"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
