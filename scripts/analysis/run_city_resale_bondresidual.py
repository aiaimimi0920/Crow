"""Score fixed provincial contrasts after producing both forecast panels."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_bondresidual as model
from .city_fold_harness import run
from .city_resale_chainbias import audit
from .city_resale_localbond_source import FACTS as SOURCE
from .city_resale_provinceweak import clocks
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_ridership import FACTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-localbond-20261216-v1.json"
PARENT_SHA = "35b21c2357db84c420f92093068428c7230d12e405c17d067c23efb21b01b879"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BONDRESIDUAL_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4d28efad21aeed8ff58eeb1becc2d6d1e3559f5ae67a6937a38ed349f8866dc8"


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
    data = json.loads(_verified(ROOT / SOURCE, doc["sources"][SOURCE]))
    stamp = min(r["daily"]["retrieved"] for r in data["series"].values())
    results = {}
    for stage, g in read(doc, PANEL).items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("review actual retrieval")
        prior = doc["publication_proxy"][stage]
        tape = model.replay(
            g,
            cal,
            {"initial": 2, "revision": 1}[stage],
            mapping,
            data["columns"],
            prior["calendar"],
        )
        mech = model.decompose(tape, mapping)
        z = results[stage] = {
            "checks": {"independent": False, "mechanism": mech["ok"]},
            "results": {},
            "mechanism": mech,
            "corrections": {
                w["origin"]: [w["last"], w["moves"]] for w in tape if w["moves"]
            },
        }
        for name in ("primary", "other48", "market16"):
            keys = g["groups"][name]
            seq = tape if name == "primary" else tape[19:]
            q = z["results"][name] = audit(seq, keys)
            if q["all"]["scores"]["A"] != g["results"][name]["all"]["scores"]["A"]:
                raise ValueError("baseline changed")
            q["support"] = model.support(seq, keys)
            z["checks"][name] = q["direction_ok"]
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bondresidual"
    )
    out.update(
        independent_city_verified=False,
        post_hoc=True,
        earliest_bond_retrieval=stamp,
    )
    return out


if __name__ == "__main__":
    run(build)
