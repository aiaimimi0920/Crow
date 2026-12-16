"""Test sustained, vintage-confirmed nine-city declines against the fixed panel."""

import json
from datetime import datetime

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_ninepulse as model
from .city_fold_harness import run
from .city_resale_ninepulse_source import TABLE
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-quotatail-20261216-v1.json"
PARENT_SHA = "9773b21cb741e548b23c593539de80554e5f33c15cd3706cc697f5a87b0b1287"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_NINEPULSE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "90d561d6c48af9da9e854b1bfa3f9760402db292e11d5644cfcd0c34703fccda"
SOURCE = "scripts/analysis/city_resale_ninepulse_source.py"
SOURCE_SHA = "95d70d05436b4c954a05ad85ca0dbcfcc2e3015eb2481a4cab285b179aaab860"
TABLE_SHA = "865910a1f367bb285e99b74037793fb83a7446ff13cbdd7677ac1d4dee590b04"
POLICY = "city-resale-quotaprint-20261216-v1.json"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    _verified(ROOT / SOURCE, SOURCE_SHA)
    doc["code_sha256"][SOURCE] = SOURCE_SHA
    data = json.loads(_verified(TABLE, TABLE_SHA))
    doc["sources"].update(
        {PROTOCOL: PROTOCOL_SHA, TABLE.relative_to(ROOT).as_posix(): TABLE_SHA}
    )
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    policy = read(doc, POLICY)
    reports = data["reports"]
    times = [datetime.fromisoformat(r["retrieved"]) for r in reports + data["catalogs"]]
    if any(t.tzinfo != BEIJING or t > datetime.now(BEIJING) for t in times):
        raise ValueError("invalid retrieval stamp")
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= str(min(times).date()):
            raise ValueError("review issue overlap")
        tape = model.replay(g, stage, cal, reports)
        z = results[stage] = score(g, tape, cal)
        model.audit(z, tape, policy[stage]["rows"])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_ninepulse"
    )
    out.update(
        independent_city_verified=False,
        post_hoc=True,
        revisions=model.revisions(reports),
        ninepulse_retrieved=[min(times).isoformat(), max(times).isoformat()],
    )
    return out


if __name__ == "__main__":
    run(build)
