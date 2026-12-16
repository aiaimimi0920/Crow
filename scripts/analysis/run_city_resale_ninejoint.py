"""Compare simultaneous new and resale volume at the original decision clock."""

import json

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_ninejoint as model
from .city_fold_harness import run
from .city_resale_ninejoint_source import EARLY, LATE, TABLE
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-ninebreadth-20261216-v1.json"
PARENT_SHA = "27193826054b4f39e44cedf7ed2c3241ae873e5ad2244fe995aa62a0227e1320"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_NINEJOINT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4df4bb48a61b1cdd2b2cbc3dcf7a7ffc1f1b561839d68d4c3569d85ef770c71a"
SOURCE = "scripts/analysis/city_resale_ninejoint_source.py"
SOURCE_SHA = "e32e1cb6b76d8931403e6e83024e8e45da3584c4dcb3787a6365186e45d7df23"
TABLE_SHA = "2f31fb08525d1b7e2d88d0a2e70fcba6f4bee8828f1ed3565d80410a2bd8d9a9"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    _verified(ROOT / SOURCE, SOURCE_SHA)
    doc["code_sha256"][SOURCE] = SOURCE_SHA
    doc["sources"].update(
        {PROTOCOL: PROTOCOL_SHA, TABLE.relative_to(ROOT).as_posix(): TABLE_SHA}
    )
    new_home = json.loads(_verified(TABLE, TABLE_SHA))
    reports = []
    for path in (EARLY, LATE):
        raw = _verified(path, doc["sources"][path.relative_to(ROOT).as_posix()])
        for r in json.loads(raw)["reports"]:
            if "skip" not in r:
                reports.append(dict(r, cities=9) if path == EARLY else r)
    if len(reports) != 199 or new_home.keys() != {r["id"] for r in reports}:
        raise ValueError("different reports")
    first = min(r["retrieved"] for r in reports)
    cal, _ = sources(doc, books)
    prior = read(doc, "city-resale-nineturn-20261216-v1.json")
    results = {}
    for stage, g in read(doc, PANEL).items():
        if max(w["issued_on"] for w in g["windows"]) >= first[:10]:
            raise ValueError("review actual retrieval")
        tape = model.replay(g, stage, cal, reports, new_home)
        z = results[stage] = score(g, tape, cal)
        model.audit(z, prior[stage], cal)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_ninejoint"
    )
    out.update(independent_city_verified=False, post_hoc=True, earliest_report=first)
    return out


if __name__ == "__main__":
    run(build)
