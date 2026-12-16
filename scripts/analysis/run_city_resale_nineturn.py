"""Transfer the nine-city experiment without crossing publication scope changes."""

import json
from datetime import datetime

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_nineturn as model
from .city_fold_harness import run
from .city_resale_ninepulse_source import TABLE as EARLY
from .city_resale_nineturn_source import TABLE
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-ninepulse-20261216-v1.json"
PARENT_SHA = "d112edc62e2e8d9b38608a00b38d87d2415f7018f4cdc6fc53b3dcc46cb5ee90"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_NINETURN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "6a12fb14979c0cb5625f01506b98837da7b02ee98efa5a3e249c037697cddc2c"
SOURCE = "scripts/analysis/city_resale_nineturn_source.py"
SOURCE_SHA = "36a035156349c8364437281d3337f76db9696c1108c4145fbcb03db6ce7c52ca"
TABLE_SHA = "715f3221d6556f9061544dcebd66d8aafcf9d76204749a5d31287bafeed59856"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    _verified(ROOT / SOURCE, SOURCE_SHA)
    doc["code_sha256"][SOURCE] = SOURCE_SHA
    data = json.loads(_verified(TABLE, TABLE_SHA))
    early = json.loads(
        _verified(EARLY, doc["sources"][EARLY.relative_to(ROOT).as_posix()])
    )
    doc["sources"].update(
        {PROTOCOL: PROTOCOL_SHA, TABLE.relative_to(ROOT).as_posix(): TABLE_SHA}
    )
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    reports = [dict(r, cities=9) for r in early["reports"]] + data["reports"]
    times = [
        datetime.fromisoformat(r["retrieved"])
        for r in reports + early["catalogs"] + data["catalogs"]
    ]
    if any(t.tzinfo != BEIJING or t > datetime.now(BEIJING) for t in times):
        raise ValueError("invalid retrieval stamp")
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= str(min(times).date()):
            raise ValueError("review issue overlap")
        tape = model.replay(g, stage, cal, reports)
        z = results[stage] = score(g, tape, cal)
        model.audit(z, tape, doc["publication_proxy"][stage])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_nineturn"
    )
    out.update(
        independent_city_verified=False,
        post_hoc=True,
        nineturn_retrieved=[min(times).isoformat(), max(times).isoformat()],
    )
    return out


if __name__ == "__main__":
    run(build)
