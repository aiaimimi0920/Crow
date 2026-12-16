"""Score fixed provincial contrasts after producing both forecast panels."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_placegap as model
from .city_fold_harness import run
from .city_resale_chainbias import audit
from .city_resale_provinceweak import clocks
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_ridership import FACTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-placepair-20261216-v1.json"
PARENT_SHA = "36df661506beed4401bb61525621dde8f9680bf0f0383b71d118ba52436bcc43"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PLACEGAP_PROTOCOL_20261216.md"
PROTOCOL_SHA = "758d6734ce19480c7d7b4f97a8dbb9f3a2fb6fcfdecc509591d9f1d98440d71d"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    regions = json.loads(_verified(OUTPUT_ROOT / FACTS, doc["inputs"][FACTS]))[
        "regions"
    ]
    mapping, _ = clocks(books, regions)
    results = {}
    for stage, g in read(doc, PANEL).items():
        pairs = doc["publication_proxy"][stage]["pairs"]
        tape = model.replay(
            g, cal, {"initial": 2, "revision": 1}[stage], mapping, pairs
        )
        z = results[stage] = {
            "results": {},
            "checks": {"independent": False},
            "corrections": {
                w["origin"]: [None, w["moves"]] for w in tape if w["moves"]
            },
        }
        for name in ("primary", "other48", "market16"):
            keys = g["groups"][name]
            seq = tape if name == "primary" else tape[19:]
            q = z["results"][name] = audit(seq, keys)
            if q["all"]["scores"]["A"] != g["results"][name]["all"]["scores"]["A"]:
                raise ValueError("baseline changed")
            gaps = q["gap"] = model.errors(seq, pairs, keys)
            better = gaps["n"] > 0 and all(
                gaps["mae"]["P"] < gaps["mae"][a] for a in "AD"
            )
            z["checks"][name] = q["direction_ok"] and better
            q["size_ok"] &= better
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_placegap"
    )
    out.update(
        independent_city_verified=False,
        post_hoc=True,
    )
    return out


if __name__ == "__main__":
    run(build)
