"""Recheck the sealed public release calendar against an additional company source."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_landentry import study
from .city_resale_landentry_source import PARENT, SHA, SHEET
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

SHEET_SHA = "36340620bcfb5805aa691194d16f347bdbe28fa93faedf0f93e890ed132e6189"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LANDENTRY_PROTOCOL_20261216.md"
PROTOCOL_SHA = "07ef1ae341deb6ffc159d91a448aa03b2199b7ce5dc64644f71c5c7422852984"


def build_study(parent, digest, protocol, protocol_sha, sheet, sheet_sha, name):
    doc, _, _, books = corrected(parent, digest, protocol, protocol_sha)
    data = json.loads(_verified(ROOT / sheet, sheet_sha))
    doc["sources"].update({protocol: protocol_sha, sheet: sheet_sha})
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    first = min(
        r["retrieved"] for book in data.values() for r in book["reports"].values()
    )
    if any(w["issued_on"] >= first[:10] for g in panel.values() for w in g["windows"]):
        raise ValueError("review live boundary")
    results = {s: study(g, s, cal, old[s], data) for s, g in panel.items()}
    out = receipt(doc, results, parent, digest, protocol_sha, name)
    source = "scripts/analysis/" + name + "_source.py"
    out["code_sha256"][source] = sha256((ROOT / source).read_bytes()).hexdigest()
    out.update(
        post_hoc=True, independent_city_verified=False, first_project_retrieval=first
    )
    return out


def build():
    return build_study(
        PARENT, SHA, PROTOCOL, PROTOCOL_SHA, SHEET, SHEET_SHA, "city_resale_landentry"
    )


if __name__ == "__main__":
    run(build)
