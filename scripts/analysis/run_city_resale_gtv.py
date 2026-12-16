"""Measure the first actionable issue, not the end of the reporting quarter."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_gtv as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-brokerlead-20261216-v1.json"
PARENT_SHA = "6d1e6692344b3b790acd60b4ce93737e1bc8b4e07da0c596a0e41b5f01aa7ad7"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_GTV_PROTOCOL_20261216.md"
PROTOCOL_SHA = "8ff122b8069e5a901d806be4a5faaf1d56be77d2fdeb1b1b94c5af20c75f9246"
REGISTER = "city-resale-fundsign-20261216-v1.json"


def study(g, cal, data, delay):
    tape = model.replay(g, data, delay)
    z = score(g, tape, cal)
    z["news"] = {w["origin"]: w["news"] for w in tape if w["news"]}
    for k in ("primary", "other48", "market16"):
        reports = model.by_report(tape, g["groups"][k])
        z["signal"][k]["reports"] = reports
        if sum(v["net"] for v in reports.values()) != z["audit"][k]["D"]["net"]:
            raise ValueError("unreconciled channel actions")
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    code = "scripts/analysis/city_resale_gtv_source.py"
    doc["code_sha256"][code] = sha256((ROOT / code).read_bytes()).hexdigest()
    cal, _ = sources(doc, books)
    data, first = model.sources(doc)
    book = json.loads(_verified(OUTPUT_ROOT / REGISTER, doc["inputs"][REGISTER]))[
        "registrations"
    ]
    results = {}
    for stage, g in read(doc, PANEL).items():
        if max(w["issued_on"] for w in g["windows"]) >= first[:10]:
            raise ValueError("review actual retrieval")
        z = results[stage] = study(g, cal, data, 0)
        z["delay"] = study(g, cal, data, 7)
        z["checks"]["new_period"] = False
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_gtv")
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        first_gtv_retrieval=first,
        comparison=model.reconcile(book, data),
    )
    return out


if __name__ == "__main__":
    run(build)
